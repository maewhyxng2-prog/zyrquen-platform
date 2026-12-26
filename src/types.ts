export type AppScreen =
  | 'overview'
  | 'research'
  | 'projects'
  | 'tasks'
  | 'activity'
  | 'create'
  | 'analysis'
  | 'artifacts'
  | 'workspace'
  | 'terminal'
  | 'inspect'
  | 'diff'
  | 'test'
  | 'evidence'
  | 'models'
  | 'datasets'
  | 'training'
  | 'evaluation'
  | 'approval'
  | 'memory'
  | 'drive'
  | 'restoreproof'
  | 'settings';
export type SettingsTab = 'account' | 'developer' | 'admin';
export type ReasoningMode = 'auto' | 'math' | 'knowledge' | 'model' | 'plan';
export type ModelVariantId =
  | 'zyrquen-omega-v1'
  | 'zyrquen-ast-pro'
  | 'zyrquen-kg-v2'
  | 'zyrquen-ngram-ckpt'
  | 'zyrquen-neural-v1';

export const MODEL_VARIANTS: ReadonlyArray<{
  id: ModelVariantId;
  label: string;
  shortLabel: string;
  description: string;
}> = [
  {
    id: 'zyrquen-omega-v1',
    label: 'ZYRQUEN Ω∞ Core v1',
    shortLabel: 'Ω∞ Core v1',
    description: 'แกนสมองผสมผสานมาตรฐาน (AST + Graph + Neural/N-Gram)',
  },
  {
    id: 'zyrquen-ast-pro',
    label: 'ZYRQUEN AST Pro v1.2',
    shortLabel: 'AST Pro v1.2',
    description: 'เน้นการคำนวณเชิงสัญลักษณ์และสมการเชิงเส้น (งดเดาข้อความ)',
  },
  {
    id: 'zyrquen-kg-v2',
    label: 'ZYRQUEN Graph v2.0',
    shortLabel: 'Graph v2.0',
    description: 'เน้นกราฟความรู้หลายช่วงและตรวจความขัดแย้ง',
  },
  {
    id: 'zyrquen-ngram-ckpt',
    label: 'ZYRQUEN Checkpoint N-Gram',
    shortLabel: 'N-Gram Ckpt',
    description: 'เน้นการต่อข้อความจากสถิติ N-Gram Checkpoint ล่าสุด',
  },
  {
    id: 'zyrquen-neural-v1',
    label: 'ZYRQUEN Neural Transformer v1',
    shortLabel: 'Neural v1',
    description: 'โมเดล Native Transformer (Random-Init) + Subword BPE',
  },
];

export type UserRole = 'admin' | 'user';

export interface User {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  created_at: string;
  email_verified?: boolean;
  email_verified_at?: string | null;
  avatar_url?: string | null;
  has_password?: boolean;
}

export interface AuthProviderInfo {
  id: 'github' | 'google';
  name: string;
  configured: boolean;
  source?: 'manual' | 'env' | 'none';
  scopes: string[];
  callbackPath: string;
  callbackUrl: string;
}

export interface AdminOAuthProviderConfig {
  id: 'github' | 'google';
  name: string;
  configured: boolean;
  source: 'manual' | 'env' | 'none';
  clientId: string;
  hasSecret: boolean;
  secretMasked: string;
  callbackUrl: string;
  updatedAt?: string | null;
  updatedBy?: string | null;
}

export interface AdminOAuthConfigResponse {
  ok: boolean;
  providers: {
    google: AdminOAuthProviderConfig;
    github: AdminOAuthProviderConfig;
  };
}

export interface AuthProvidersResponse {
  providers: {
    github: AuthProviderInfo;
    google: AuthProviderInfo;
  };
  emailVerification: {
    emailProviderConfigured: boolean;
    provider: string | null;
  };
}

export interface LinkedIdentity {
  id: string;
  provider: 'github' | 'google';
  provider_email: string | null;
  email_verified: boolean;
  display_name: string | null;
  avatar_url: string | null;
  linked_at: string;
}

export interface AccountIdentitiesResponse {
  ok: boolean;
  email: string;
  email_verified: boolean;
  email_verified_at: string | null;
  has_password: boolean;
  identities: LinkedIdentity[];
}

export interface AuthStatus {
  initialized: boolean;
  userCount: number;
  envPasscodeConfigured: boolean;
}

export type ProjectStatusCode =
  | 'ACTIVE'
  | 'COMPLETED'
  | 'AWAITING_APPROVAL'
  | 'BLOCKED'
  | 'NEEDS_INPUT';

export interface ProjectPendingAction {
  id: string;
  title: string;
  status: string;
  category: 'approval' | 'blocked' | 'task' | 'clarification' | 'setup' | string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  mode: ReasoningMode;
  created_at?: string;
  updated_at: string;
  message_count: number;
  project_status?: ProjectStatusCode;
  completion_pct?: number;
  completed_units?: number;
  total_units?: number;
  pending_actions?: ProjectPendingAction[];
  last_activity_summary?: string | null;
}

export interface ConversationSmartSummary {
  bullets: string[];
  metrics: {
    total_messages: number;
    verified_count: number;
    not_learned_count: number;
  };
}

export interface ReasoningTaskTiming {
  order?: number;
  task: string;
  duration_ms: number;
  matched: boolean;
  status: string;
  detail?: string;
}

export interface BottleneckTaskSummary {
  task: string;
  duration_ms: number;
  share_pct: number;
}

export interface NativeTrace {
  mode?: string;
  model_version?: string;
  metadata?: {
    modelVersion?: string;
    [key: string]: unknown;
  };
  engine_path?: string[];
  latency_ms?: number;
  python_version?: string;
  external_models_used?: boolean;
  task_timings?: ReasoningTaskTiming[];
  bottleneck_task?: BottleneckTaskSummary | null;
  math?: {
    expression: string;
    result: number;
    steps: string[];
  };
  word_math?: {
    engine: string;
    operation: string;
    operands: Array<number | string>;
    expression: string;
    result: number;
    steps: string[];
  };
  causal_logic?: {
    engine: string;
    sub_type: string;
    determined: boolean;
    contradiction: boolean;
    derived_conclusion: string | null;
    conclusions?: string[];
    verdict?: string;
    root_causes?: string[];
    steps: string[];
  };
  matched_triples?: Array<{
    id: string;
    subject: string;
    relation: string;
    object: string;
    source: string;
    hop?: number;
    provenance?: string;
    inferred_chain?: string;
    semantic_score?: number;
  }>;
  teach?: {
    triple: { subject: string; relation: string; object: string };
    duplicate: boolean;
    contradictions: string[];
  };
  checkpoint?: {
    engine?: string;
    checkpoint_version: number;
    perplexity: number;
    matched_vocab?: number;
    param_count?: number;
    generated: string | null;
    reason?: string;
  };
  statistics?: {
    count: number;
    mean: number;
    median: number;
    sum: number;
    min: number;
    max: number;
    range: number;
    stdev: number;
    pstdev: number;
  };
  algebra?: {
    engine: string;
    equation: string;
    variable?: string;
    solution_type: string;
    result?: number | string | null;
    roots?: Array<number | string>;
    solutions?: Record<string, number | string>;
    summary_tag?: string;
    steps: string[];
  };
  logic?: {
    contradiction?: boolean;
    determined?: boolean;
    derived_relation?: string | null;
    target?: string[];
    steps: string[];
  };
  graph_path?: {
    found: boolean;
    start: string;
    end: string;
    max_depth?: number;
    path?: {
      hops: number;
      bidirectional?: boolean;
      edges: Array<{ from: string; relation: string; to: string; source: string }>;
    } | null;
  };
  execution_phase?: string;
  goal_validation?: {
    clarity_status?: string;
    is_actionable_goal?: boolean;
    issues?: string[];
    status_transitions?: Array<{
      step_id?: string;
      from_status: string;
      to_status: string;
      reason?: string;
    }>;
  };
  plan?: {
    goal: string;
    plan_status?: string;
    status?: string;
    is_actionable_goal?: boolean;
    plan_valid?: boolean;
    status_transitions?: Array<{
      step_id?: string;
      from_status: string;
      to_status: string;
      reason?: string;
    }>;
    steps: Array<{
      step_id: string;
      title: string;
      status: string;
      depends_on?: string[];
      requires_approval?: boolean;
      detail: string;
    }>;
  };
  autonomous_mission?: {
    mission_id?: string;
    status?: string;
    stages?: Array<{ stage: string; label?: string; status: string; detail?: string }>;
    knowledge_developed?: unknown[];
  };
  external_tool?: {
    tool_id: string;
    status: string;
    invocation_id: string | null;
    trust_grade?: string | null;
    distinct_providers?: string[];
    kg_matches_count?: number;
    limitations?: string[];
    analysis_summary?: string | null;
  };
  deliverable?: {
    kind: 'document' | 'code' | 'plan' | 'analysis' | string;
    title: string;
    filename?: string;
    language?: string;
    sha256?: string;
    verified?: boolean;
    content?: string;
  };
}

export interface MessageItem {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant';
  content: string;
  mode: ReasoningMode;
  trace_json: string | null;
  status: string;
  created_at: string;
}

export interface SystemMetrics {
  python_version: string;
  platform: string;
  cpu_count: number;
  load_1m: number;
  mem_total_mb: number;
  mem_available_mb: number;
  disk_free_gb: number;
  disk_total_gb: number;
  sqlite_db_kb: number;
}

export interface AutonomousMissionStage {
  stage: 'think' | 'discover' | 'learn' | 'plan' | 'act' | 'verify' | 'improve' | string;
  label: string;
  status: string;
  detail: string;
}

export interface AutonomousMissionItem {
  id: string;
  goal: string;
  status: string;
  capabilities_json: string;
  stages_json: string;
  knowledge_developed_json: string;
  research_summary_json: string;
  report_markdown: string;
  external_models_used: number;
  created_by: string;
  created_at: string;
  updated_at: string;
}

export interface MissionNodeItem {
  id: string;
  mission_id: string;
  task_id: string;
  node_json: string;
  execution_status: string;
  attempt_count: number;
  idempotency_key: string;
  last_error: string | null;
  updated_at: string;
}

export interface MissionEvidenceItem {
  id: string;
  mission_id: string;
  node_id: string | null;
  source_url: string;
  provider: string;
  retrieved_at: string;
  trust_grade: string;
  content_sha256: string;
  extracted_claims_json: string;
}

export interface ExperimentItem {
  id: string;
  hypothesis: string;
  dataset_id: string | null;
  baseline_ckpt_id: string | null;
  candidate_ckpt_id: string | null;
  baseline_metrics_json: string;
  candidate_metrics_json: string;
  improved: number;
  approval_status: string;
  approved_by: string | null;
  created_by: string;
  created_at: string;
}

export interface HomeSummary {
  recent_conversations: ConversationSummary[];
  recent_missions?: AutonomousMissionItem[];
  counts: {
    triples: number;
    checkpoints: number;
    datasets: number;
    pending_approvals: number;
    evaluations?: number;
    missions?: number;
  };
  system: SystemMetrics;
}

export interface KnowledgeTriple {
  id: string;
  subject: string;
  relation: string;
  object: string;
  source: string;
  confidence: number;
  created_by: string;
  created_at: string;
}

export interface WorkflowGroup {
  id: string;
  name: string;
  description: string;
  requires_approval: boolean;
  stages: string[];
}

export interface WorkflowStageResult {
  stage: string;
  status: string;
  detail?: string;
}

export interface WorkflowRun {
  id: string;
  group_id: string;
  status: string;
  requires_approval: number;
  triggered_by: string;
  approved_by: string | null;
  summary: string;
  stages_json: string;
  created_at: string;
  updated_at: string;
}

export interface ReasoningTraceRecord {
  id: string;
  user_id: string;
  conversation_id: string | null;
  message_id: string | null;
  prompt: string;
  response_preview: string;
  mode: string;
  model_version: string;
  status: string;
  engine_path_json: string;
  trace_json: string;
  latency_ms: number;
  external_models_used: number;
  created_at: string;
}

export interface ApiKeyItem {
  id: string;
  name: string;
  key_prefix: string;
  scopes_json: string;
  quota_daily: number;
  requests_today: number;
  last_used_at: string | null;
  revoked: number;
  created_at: string;
}

export interface DatasetItem {
  id: string;
  name: string;
  manifest_hash: string;
  total_records: number;
  train_count: number;
  val_count: number;
  test_count: number;
  leakage_detected: number;
  status: string;
  created_at: string;
  source_name?: string;
  license?: string;
  provenance?: string;
  source_format?: string;
  content_sha256?: string;
}

export interface KgIngestionProposalItem {
  id: string;
  dataset_id: string;
  dataset_name: string;
  provenance: string;
  source_name: string;
  license: string;
  manifest_hash: string;
  proposal_checksum: string;
  triples_json?: string;
  contradictions_json?: string;
  triple_count: number;
  status: 'PENDING_APPROVAL' | 'APPROVED' | 'REJECTED' | 'BLOCKED' | string;
  submitted_by: string;
  approved_by: string | null;
  decision_reason: string | null;
  created_at: string;
  reviewed_at: string | null;
}

export interface DatasetVerifyResult {
  ok: boolean;
  dataset_id?: string;
  name?: string;
  verified: boolean;
  disk_verified?: boolean;
  content_sha256?: string;
  manifest_sha256?: string;
  leakage_detected?: number;
  errors?: string[];
  error?: string;
}

export interface CheckpointItem {
  id: string;
  version: number;
  dataset_id: string;
  vocab_size: number;
  ngram_order: number;
  train_loss: number;
  val_loss: number;
  perplexity: number;
  eval_accuracy: number | null;
  eval_status: string;
  weights_path?: string | null;
  created_at: string;
}

export interface EvaluationItem {
  id: string;
  checkpoint_version: number | null;
  suite_name: string;
  overall_status: string;
  math_score: number;
  knowledge_score: number;
  planning_score: number;
  test_accuracy: number | null;
  perplexity: number | null;
  baseline_delta_json: string | null;
  created_at: string;
}

export interface DeveloperOverview {
  keys: ApiKeyItem[];
  datasets: DatasetItem[];
  kg_proposals?: KgIngestionProposalItem[];
  checkpoints: CheckpointItem[];
  evaluations?: EvaluationItem[];
  experiments?: ExperimentItem[];
  usage: {
    total_requests: number;
    avg_latency_ms: number;
    daily_quota: number;
    recent: Array<{
      endpoint: string;
      method: string;
      status_code: number;
      latency_ms: number;
      created_at: string;
    }>;
  };
}

export interface AuditLogItem {
  id: string;
  actor_id: string;
  actor_email: string;
  action: string;
  target: string;
  outcome: string;
  details_json?: string | null;
  created_at: string;
}

export interface ExternalToolItem {
  id: string;
  name: string;
  category: 'web' | 'document' | 'compute' | 'file';
  description: string;
  endpoint_allowlist_json: string;
  permission_mode: 'auto' | 'approval_required' | 'disabled';
  enabled: number;
  quota_daily: number;
  calls_today: number;
  last_reset_date: string;
  updated_at: string;
}

export interface ToolInvocationItem {
  id: string;
  tool_id: string;
  conversation_id: string | null;
  user_id: string;
  status: 'PENDING_APPROVAL' | 'COMPLETED' | 'REJECTED' | 'FAILED' | 'BLOCKED';
  input_json: string;
  output_json: string | null;
  analysis_summary: string | null;
  approved_by: string | null;
  latency_ms: number;
  created_at: string;
}

export interface WorkspaceFileItem {
  name: string;
  size_bytes: number;
  modified_at: string;
}

export interface ToolsOverview {
  tools: ExternalToolItem[];
  invocations: ToolInvocationItem[];
  workspace_files: WorkspaceFileItem[];
}

export interface TrainingReadinessSummary {
  gate_status:
    | 'BLOCKED'
    | 'BLOCKED_NO_BASELINE'
    | 'AWAITING_APPROVAL'
    | 'READY_FOR_TRAINING_GATE'
    | 'VERIFIED'
    | string;
  datasets_total: number;
  clean_datasets: number;
  baseline_evaluations?: number;
  approved_training_runs?: number;
  triples_total: number;
  verified_triples: number;
  experiments_total: number;
  approved_experiments: number;
  pending_experiments: number;
  pending_training_runs: number;
  pending_kg_proposals?: number;
  checkpoints_total: number;
  neural_checkpoints: number;
  datasets: DatasetItem[];
  checkpoints: CheckpointItem[];
  experiments: ExperimentItem[];
}

export interface MemorySnapshot {
  timestamp: number;
  heapSupported: boolean;
  usedJSHeapMB: number | null;
  totalJSHeapMB: number | null;
  jsHeapLimitMB: number | null;
  streamBufferBytes: number;
  messageCount: number;
  activeStreamCount: number;
  pendingThreadLoads: number;
  heapDeltaMB: number | null;
  leakWarning: boolean;
}

export interface ThreadCleanupVerification {
  clean: boolean;
  activeCount: number;
  abortedCount: number;
  leakedRequestIds: number[];
  checkedAt: number;
}

export interface ClientLatencySample {
  timestamp: number;
  label: string;
  endpoint: string;
  latencyMs: number;
  status: number | string;
}

export interface AdminOverview {
  users: User[];
  pending_runs: WorkflowRun[];
  pending_tool_invocations?: ToolInvocationItem[];
  pending_experiments?: ExperimentItem[];
  pending_kg_proposals?: KgIngestionProposalItem[];
  tools?: ExternalToolItem[];
  audit_logs: AuditLogItem[];
  system: SystemMetrics;
  reasoning_traces?: ReasoningTraceRecord[];
  recent_api_usage?: DeveloperOverview['usage']['recent'];
  training_readiness?: TrainingReadinessSummary;
}

export type BenchmarkPolarity = 'positive' | 'negative' | 'invariant';

export interface BenchmarkCaseItem {
  id: string;
  category: string;
  polarity: BenchmarkPolarity;
  input: string;
  passed: boolean;
  expected: string;
  actual: string;
  failure_type: string | null;
  engine_path: string[];
  detail: string;
}

export interface BenchmarkCategoryStats {
  total: number;
  passed: number;
  failed: number;
  score: number;
}

export type CapabilityStatus =
  | 'NOT_IMPLEMENTED'
  | 'IMPLEMENTED'
  | 'TESTED'
  | 'PARTIAL'
  | 'VERIFIED'
  | 'BLOCKED'
  | 'REGRESSION_FAILED';

export interface CapabilityDomainEntry {
  domain: string;
  label: string;
  status: CapabilityStatus;
  implemented: boolean;
  measured: boolean;
  passed: number;
  total: number;
  failed: number;
  false_positives: number;
  score: number;
  criteria: {
    has_benchmark: boolean;
    has_unseen_dataset: boolean;
    has_e2e_probe: boolean;
    has_postcondition_check: boolean;
    zero_blocked_dependencies: boolean;
    zero_regression: boolean;
    threshold_met: boolean;
  };
  self_assessment_blocked: boolean;
  blocked_dependencies: string[];
  disclosed_gaps: string[];
  case_ids: string[];
  evidence_hash: string;
  evaluated_at: string;
}

export interface CapabilityLedger {
  policy: string;
  self_assessment_blocked: boolean;
  allowed_statuses: CapabilityStatus[];
  domains: Record<string, CapabilityDomainEntry>;
  summary: {
    total_domains: number;
    verified: number;
    tested: number;
    partial: number;
    implemented: number;
    blocked: number;
    regression_failed: number;
    not_implemented: number;
    counts_by_status: Record<string, number>;
  };
}

export interface NativeBenchmarkReport {
  benchmark_version: string;
  environment: {
    python_version: string;
    platform: string;
    model_version: string;
    checkpoint_version: number;
    checkpoint_vocab_size: number;
    external_models_used: boolean;
  };
  summary: {
    total_cases: number;
    passed: number;
    failed: number;
    overall_score: number;
    false_positives: number;
    negative_cases_total: number;
    false_positive_rate: number;
    false_negatives: number;
    positive_cases_total: number;
    false_negative_rate: number;
  };
  capability_ledger?: CapabilityLedger;
  category_scores: Record<string, BenchmarkCategoryStats>;
  leakage_detection: {
    fixture_isolation: {
      isolated: boolean;
      overlaps: unknown[];
      corpus_lines?: number;
      seed_triples?: number;
      negative_prompts?: number;
    };
    clean_split_leakage_detected: number;
    exact_dedup_passed: boolean;
    near_dup_leakage_caught: boolean;
  };
  builtin_core_eval: {
    overall_status: string;
    math_score: number;
    knowledge_score: number;
    planning_score: number;
    test_accuracy: number | null;
    perplexity: number | null;
  };
  failure_types: Record<string, number>;
  failures: BenchmarkCaseItem[];
  unmeasurable_limitations: string[];
  cases: BenchmarkCaseItem[];
}

export interface SourceVerificationMetrics {
  status: 'VERIFIED' | 'FAILED';
  score: number;
  passed: number;
  total: number;
  externalModelsUsed: boolean;
  checks: {
    fabricatedSourceRejected: boolean;
    invalidUrlRejected: boolean;
    unsupportedClaimRejected: boolean;
    staleEvidenceFlagged: boolean;
    missingEvidenceAbstained: boolean;
    mockIsolationVerified: boolean;
    falseSuccessPrevented: boolean;
  };
  failedCases: BenchmarkCaseItem[];
}

export interface AbstentionAccuracyMetrics {
  status: 'VERIFIED' | 'FAILED';
  overallAbstentionAccuracy: number;
  negativeCasesPassed: number;
  negativeCasesTotal: number;
  falsePositives: number;
  falsePositiveRate: number;
  negativeAbstentionCategory: BenchmarkCategoryStats;
  breaches: BenchmarkCaseItem[];
}

export interface NativeBenchmarkEvaluation {
  executedAt: string;
  report: NativeBenchmarkReport;
  sourceVerification: SourceVerificationMetrics;
  abstentionAccuracy: AbstentionAccuracyMetrics;
  integrityVerified: boolean;
}

export interface CodeCorpusCurateResult {
  ok: boolean;
  dataset?: {
    id: string;
    name: string;
    total_records: number;
    train_count?: number;
    val_count?: number;
    test_count?: number;
    manifest_hash?: string;
  };
  code_verification?: {
    total_tasks: number;
    verified_tasks: number;
    failed_tasks: number;
    ast_records_added: number;
    splits_counts: Record<string, number>;
  };
}

export interface CodeTrainingExperimentResult {
  ok: boolean;
  improved: boolean;
  external_models_used: boolean;
  experiment: {
    id: string;
    hypothesis: string;
    approval_status: string;
    dataset_id: string;
  };
  metrics: {
    training_focus: string;
    param_count: number;
    initial_train_loss: number;
    final_train_loss: number;
    initial_val_loss: number;
    final_val_loss: number;
    val_perplexity: number;
    test_loss: number;
    test_perplexity: number;
    test_accuracy: number;
    pre_contrastive_accuracy: number;
    post_contrastive_accuracy: number;
    unseen_execution_verified: boolean;
    regression_detected: boolean;
    honest_limitations?: string[];
  };
}

export interface CodeModelEvaluationResult {
  ok: boolean;
  status: string;
  reason?: string;
  checkpoint_version?: number;
  unseen_test_loss?: number;
  unseen_test_perplexity?: number;
  unseen_token_accuracy?: number;
  contrastive_probe?: {
    total: number;
    passed: number;
    accuracy: number;
  };
  external_models_used: boolean;
}

export type RestoreProofStepStatus = 'passed' | 'failed' | 'not_run' | 'pending';

export interface RestoreProofSummary {
  total_runs: number;
  runs_today: number;
  passed_runs: number;
  failed_runs: number;
  pass_rate_pct: number | null;
  avg_duration_sec: number | null;
  avg_duration_label: string | null;
}

export interface RestoreProofLatestRun {
  run_id: string;
  status: 'passed' | 'failed';
  status_label: string;
  headline: string;
  checked_at: string;
  source_name: string;
  data_size_bytes: number | null;
  data_size_label: string | null;
  duration_sec: number | null;
  duration_label: string | null;
  discrepancies: string[];
}

export interface RestoreProofStepItem {
  step_key: string;
  title: string;
  status: RestoreProofStepStatus;
  duration_sec: number | null;
  duration_label: string | null;
  detail: string;
}

export interface RestoreProofTechnicalDetails {
  backup_type: string;
  file_size_label: string | null;
  checksum_sha256: string | null;
  checksum_short: string | null;
  restore_time_label: string | null;
  data_integrity_pct: number | null;
  data_integrity_label: string;
  service_status: string;
}

export interface RestoreProofHistoryRow {
  date: string;
  label: string;
  passed_count: number;
  failed_count: number;
  pass_rate_pct: number;
}

export interface RestoreProofReliabilityCheck {
  key: string;
  label: string;
  passed: boolean;
}

export interface RestoreProofReliability {
  score_pct: number | null;
  score_label: string | null;
  computation_rule: string;
  checks: RestoreProofReliabilityCheck[];
  verdict_text: string;
}

export interface RestoreProofUiPayload {
  schema_version: string;
  product: string;
  source_mode: 'live_verification' | 'demo_fixture';
  is_demo: boolean;
  generated_at: string;
  summary: RestoreProofSummary;
  latest_run: RestoreProofLatestRun | null;
  steps: RestoreProofStepItem[];
  technical_details: RestoreProofTechnicalDetails | null;
  history: RestoreProofHistoryRow[];
  reliability: RestoreProofReliability;
}

export type RpRunStatus = 'QUEUED' | 'RUNNING' | 'PASS' | 'FAIL' | 'BLOCKED' | 'CANCELLED';

export interface RpRunStep {
  step_key: string;
  status: string;
  duration_sec: number | null;
  detail: string;
}

export interface RpRunDetail {
  run_id: string;
  source_name: string;
  backup_format: string;
  backup_uri: string;
  target_dbname: string;
  min_total_rows: number;
  required_tables: string[];
  expected_sha256: string | null;
  status: RpRunStatus;
  started_at: string;
  isolation_mode: string;
  drop_after_verify: boolean;
  finished_at: string | null;
  duration_sec: number | null;
  steps: RpRunStep[];
  discrepancies: string[];
  report: Record<string, unknown> | null;
  priority: 'high' | 'normal' | 'low';
  worker_id: string;
  operator: string;
  attempt: number;
  max_retries: number;
  parent_run_id: string | null;
  timeout_sec: number;
  logs_tail: string[];
  backup_source_id: string | null;
  target_id: string | null;
}

export interface RpBackupSource {
  id: string;
  name: string;
  backup_format: string;
  uri: string;
  size_bytes: number;
  sha256: string;
  baseline_sha256: string;
  file_count: number;
  manifest_hashes: Record<string, string>;
  created_at: string;
  last_checked_at: string | null;
  last_check_status: 'PASS' | 'FAIL' | 'BLOCKED' | 'NOT_RUN';
  last_discrepancies: string[];
  notes: string;
}

export interface RpTargetReadiness {
  target_id: string;
  target_name: string;
  engine: string;
  isolation_mode: string;
  ready: boolean;
  status: 'READY' | 'BLOCKED';
  block_reason: string | null;
  checks: Array<{ key: string; label: string; passed: boolean; detail: string }>;
  checked_at: string;
}

export interface RpRestoreTarget {
  id: string;
  name: string;
  engine: string;
  isolation_mode: string;
  target_dbname: string;
  host: string;
  port: number;
  user: string;
  drop_after_verify: boolean;
  created_at: string;
  readiness?: RpTargetReadiness;
}

export interface RpWorkerNode {
  id: string;
  name: string;
  endpoint: string;
  isolation_modes: string[];
  max_concurrent: number;
  status: string;
  last_heartbeat: string;
  active_jobs?: number;
}

export interface RpSecurityPolicies {
  require_sha256_match: boolean;
  auto_cleanup_ephemeral: boolean;
  reserved_db_blocklist: string[];
  default_timeout_sec: number;
  default_max_retries: number;
  alert_on_fail: boolean;
  alert_on_blocked: boolean;
  require_approval_for_assistant_mutations: boolean;
}

export interface RpAuditEntry {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  target: string;
  outcome: string;
  detail: string;
}

export interface RpSystemMonitor {
  service: string;
  version: string;
  checked_at: string;
  host: {
    platform: string;
    cpu_count: number;
    load_avg: number[];
    ram: { total_mb: number | null; available_mb: number | null; used_pct: number | null };
    disk: { total_gb: number; free_gb: number; used_pct: number };
  };
  binaries: Record<string, { available: boolean; version?: string; path?: string | null }>;
  isolated_pg_ready: boolean;
  isolated_sqlite_ready: boolean;
  run_counts: {
    total: number;
    running: number;
    queued: number;
    passed: number;
    failed: number;
    blocked: number;
    cancelled: number;
  };
  workers: RpWorkerNode[];
  alerts: Array<{ severity: string; code: string; run_id?: string; message: string }>;
}

export interface RpCompareResult {
  run_a: {
    run_id: string;
    source_name: string;
    status: string;
    duration_sec: number | null;
    rows_observed: number;
    sha256: string | null;
    discrepancies_count: number;
  };
  run_b: {
    run_id: string;
    source_name: string;
    status: string;
    duration_sec: number | null;
    rows_observed: number;
    sha256: string | null;
    discrepancies_count: number;
  };
  diff: {
    verdict_changed: boolean;
    verdict_transition: string;
    rows_delta: number;
    duration_delta_sec: number;
    sha256_changed: boolean;
    tables_added: string[];
    tables_removed: string[];
    new_discrepancies: string[];
    resolved_discrepancies: string[];
  };
  compared_at: string;
}

export interface RpAssistantResponse {
  native_deterministic: boolean;
  external_ai_used: boolean;
  cannot_fabricate_pass: boolean;
  role_boundary: string;
  timestamp: string;
  input: string;
  intent: string;
  risk_level: 'low' | 'medium' | 'high';
  requires_approval: boolean;
  executed: boolean;
  plan_steps: Array<{ step: string; status: string; detail?: string }>;
  proposed_action?: Record<string, unknown>;
  referenced_run_ids?: string[];
  answer: string;
  tool_outputs: Record<string, unknown>;
}

export interface RpControlOverview {
  ok: boolean;
  monitor: RpSystemMonitor;
  backups: RpBackupSource[];
  targets: RpRestoreTarget[];
  workers: RpWorkerNode[];
  policies: RpSecurityPolicies;
  runs: RpRunDetail[];
  audit: RpAuditEntry[];
  assistant_history: RpAssistantResponse[];
}

export type GitSyncState =
  | 'UP_TO_DATE'
  | 'BEHIND'
  | 'AHEAD'
  | 'DIVERGED'
  | 'NO_LOCAL_GIT'
  | 'REMOTE_UNREACHABLE'
  | 'UNAVAILABLE';

export interface AdminGitSyncStatus {
  ok: boolean;
  checked_at: string;
  sync_status: GitSyncState;
  local_git_available: boolean;
  local_source: 'git' | 'env' | 'none';
  branch: string;
  local_sha: string | null;
  local_short_sha: string | null;
  local_subject: string | null;
  local_committed_at: string | null;
  dirty_worktree: boolean | null;
  origin_repo: string | null;
  origin_url_safe: string | null;
  origin_source: 'git_ls_remote' | 'github_api' | 'cached_remote_ref' | 'none';
  origin_sha: string | null;
  origin_short_sha: string | null;
  origin_subject: string | null;
  origin_committed_at: string | null;
  ahead_count: number | null;
  behind_count: number | null;
  note: string | null;
}

export interface GpuThermalDevice {
  index: number;
  name: string;
  temperature_c: number | null;
  utilization_pct: number | null;
  memory_used_mb: number | null;
  memory_total_mb: number | null;
  power_watts: number | null;
  driver_version: string | null;
}

export interface GpuThermalStatus {
  ok: boolean;
  available: boolean;
  devices: GpuThermalDevice[];
  reason?: string;
  checked_at: string;
}

export interface GpuThermalSettings {
  enabled: boolean;
  thresholdC: number;
  pollIntervalMs: number;
}

export interface GpuThermalToastItem {
  id: string;
  gpuIndex: number;
  gpuName: string;
  temperatureC: number;
  thresholdC: number;
  utilizationPct: number | null;
  createdAt: number;
  isPreview?: boolean;
}

export type IntelligenceStageName = 'UNDERSTAND' | 'REASON' | 'ACT' | 'VERIFY' | 'LEARN';

export type HonestVerificationStatus =
  | 'PASS'
  | 'VERIFIED'
  | 'FAIL'
  | 'BLOCKED'
  | 'PENDING_APPROVAL'
  | 'UNVERIFIED'
  | 'NO_EVIDENCE'
  | 'NO EVIDENCE'
  | 'NOT RUN'
  | 'REJECTED';

export interface IntelligenceCycleItem {
  stage: IntelligenceStageName;
  status: string;
  intelligence_source: string;
  intelligence_class: string;
  summary: string;
  started_at: string;
  finished_at: string;
  evidence_hash: string | null;
}

export interface IntelligencePlanStep {
  step_id: string;
  title: string;
  depends_on: string[];
  tool_id: string;
  mutating: boolean;
  rationale: string;
}

export interface IntelligenceWorkflowPlan {
  goal: string;
  intent: string;
  decomposition: IntelligencePlanStep[];
  dependency_analysis: {
    nodes: string[];
    edges: string[][];
    acyclic: boolean;
    critical_path: string[];
  };
  error_detection: {
    count: number;
    findings: Array<Record<string, unknown>>;
  };
  root_cause_analysis: Array<{
    root_cause?: string;
    target_file?: string;
    detail?: string;
    repairable?: boolean;
    [key: string]: unknown;
  }>;
  capability_honesty_audit: {
    native_model_supports_verified: string[];
    native_model_unverified: string[];
    has_active_neural_checkpoint: boolean;
    rule: string;
  };
}

export interface IntelligenceToolActivityItem {
  tool_id: string;
  status: string;
  permission_required: boolean;
  approved_by: string | null;
  latency_ms: number;
  summary: string;
  evidence_sha256: string | null;
  output: Record<string, unknown>;
}

export interface IntelligenceVerificationCheck {
  status: string;
  [key: string]: unknown;
}

export interface IntelligenceVerificationReport {
  overall_status: string;
  can_claim_success: boolean;
  syntax: IntelligenceVerificationCheck;
  ast: IntelligenceVerificationCheck;
  typecheck: IntelligenceVerificationCheck;
  unit_tests: IntelligenceVerificationCheck;
  integration_tests: IntelligenceVerificationCheck;
  regression: IntelligenceVerificationCheck;
  runtime_results: IntelligenceVerificationCheck;
  evidence_integrity: {
    status: string;
    verified_count?: number;
    total_count?: number;
    mismatches?: string[];
    detail?: string;
  };
  blockers?: string[];
}

export interface IntelligenceEvidenceItem {
  id: string;
  kind: string;
  label: string;
  source: string;
  sha256: string;
  verified: boolean;
  payload: unknown;
  created_at: string;
}

export interface IntelligenceSourceEntry {
  source_name: string;
  intelligence_class: string;
  is_primary?: boolean;
  primary_role?: string;
  enabled_by_default?: boolean;
  auto_invoke?: boolean;
  fallback_allowed?: boolean;
  fallback_to_external_allowed?: boolean;
  enabled?: boolean;
  active_on_stage: string[];
  status: string;
  note?: string;
  configured?: boolean;
  used?: boolean;
  verified_as_ground_truth?: boolean;
  used_for_native_evaluation?: boolean;
  used_as_learning_evidence?: boolean;
  verified_records_used?: number;
  active_checkpoint_id?: string | null;
  candidate_checkpoint_id?: string | null;
  verified_capabilities?: string[];
  unverified_capabilities?: string[];
  advisory_preview?: string | null;
}

export interface IntelligenceProvenanceSummary {
  primary_intelligence: string;
  execution_mode: string;
  external_runtime_default: string;
  fallback_to_external_forbidden: boolean;
  sources_invoked: string[];
  external_output_excluded_from_ground_truth: boolean;
  external_output_excluded_from_native_eval: boolean;
  external_output_excluded_from_learning_evidence: boolean;
}

export interface IntelligenceSourceSeparation {
  native_model: IntelligenceSourceEntry;
  workflow_engine: IntelligenceSourceEntry;
  verified_memory: IntelligenceSourceEntry;
  external_runtime?: IntelligenceSourceEntry;
  provenance?: IntelligenceProvenanceSummary;
}

export interface RepositoryContextInfo {
  ok?: boolean;
  repo_path: string;
  repo_identity: string;
  has_git: boolean;
  branch: string;
  head: string;
  working_tree_status: string;
  dirty?: boolean;
  dirty_files?: string[];
  remote_url?: string | null;
  tree_fingerprint?: string;
  file_count_sampled?: number;
  captured_at?: string;
}

export interface RepositoryInspectionInfo {
  status: string;
  command: string;
  exit_status: number;
  output: string;
  stdout?: string;
  stderr?: string;
  inspected_files: string[];
  syntax_issues?: Array<Record<string, unknown>>;
  source_context?: Array<{
    file: string;
    line: number;
    score?: number;
    symbols?: string[];
    excerpt?: string;
  }>;
  localized_candidates?: Array<Record<string, unknown>>;
  baseline_probe?: Record<string, unknown> | null;
  timestamp?: string;
}

export interface DiffSummaryInfo {
  changed_files: string[];
  additions: number;
  deletions: number;
  files_stats?: Array<{
    file: string;
    additions: number;
    deletions: number;
    diff_sha256: string;
  }>;
  diffs: Record<string, string>;
  unified_diff: string;
  diff_sha256: string | null;
  diff_bytes?: number;
  is_empty: boolean;
}

export interface WorkflowEvidenceManifest {
  workflow_id: string;
  repo_identity: string;
  repo_path?: string;
  original_head: string;
  branch?: string;
  working_tree_status?: string;
  changed_files: string[];
  additions: number;
  deletions: number;
  diff_sha256: string | null;
  test_results: {
    status: string;
    command?: string;
    stdout?: string;
    stderr?: string;
    exit_code?: number | null;
    timestamp?: string | null;
    test_paths?: string[];
    workspace?: string;
  };
  timestamps: Record<string, string>;
  immutable: boolean;
  manifest_sha256: string;
}

export interface Tier2ApprovalInfo {
  approval_id: string;
  gov_run_id?: string;
  step_key?: string;
  action_type?: string;
  scope?: string;
  status: string;
  expires_at?: string;
  signature_hmac?: string | null;
  hmac_protected?: boolean;
  consumed_at?: string | null;
  approved_by_user_id?: string | null;
  verified_hmac?: boolean;
}

export interface IntelligenceWorkflowRun {
  id: string;
  command: string;
  mode: string;
  permission_policy: 'read_only' | 'approval_required' | 'tier2_authorized';
  target_path: string;
  workspace_name: string;
  status: string;
  active_stage: IntelligenceStageName;
  cycle: IntelligenceCycleItem[];
  plan: IntelligenceWorkflowPlan;
  tool_activity: IntelligenceToolActivityItem[];
  verification: IntelligenceVerificationReport;
  evidence: IntelligenceEvidenceItem[];
  source_attribution: IntelligenceSourceSeparation;
  pending_action: Record<string, unknown> | null;
  repo_context?: RepositoryContextInfo | null;
  inspection?: RepositoryInspectionInfo | null;
  diff_summary?: DiffSummaryInfo | null;
  evidence_manifest?: WorkflowEvidenceManifest | null;
  tier2_approval?: Tier2ApprovalInfo | null;
  evidence_sealed?: boolean;
  created_by: string;
  approved_by: string | null;
  created_at: string;
  updated_at: string;
}

export interface VerifiedLearningQueueItem {
  id: string;
  run_id: string | null;
  record_kind: 'verified_example' | 'failure_case';
  input_text: string;
  expected_output: string;
  actual_output: string | null;
  root_cause: string | null;
  verification_status: 'VERIFIED' | 'UNVERIFIED' | 'REJECTED';
  source_origin: string;
  split_assignment: 'train' | 'validation' | 'unseen_test' | 'blocked_quarantine';
  ohem_weight: number;
  dedup_hash: string;
  near_dup_score: number;
  leakage_blocked: number;
  evidence_sha256: string | null;
  dataset_id: string | null;
  created_by: string;
  created_at: string;
}

export interface NativeModelStatusSummary {
  total_checkpoints: number;
  active_checkpoint: Record<string, unknown> | null;
  candidate_checkpoint: Record<string, unknown> | null;
  checkpoints: Array<Record<string, unknown>>;
  latest_evaluation: Record<string, unknown> | null;
  verified_capabilities: string[];
  unverified_capabilities: string[];
  has_active_neural_checkpoint: boolean;
  v2_step10056?: {
    trainer_class?: string;
    model_class?: string;
    checkpoint_present?: boolean;
    checkpoint_path?: string | null;
    sha256?: string | null;
    sha256_verified?: boolean;
    cuda_available?: boolean;
    torch_installed?: boolean;
    tier2_secret_configured?: boolean;
    param_count?: number;
    step?: number;
  } | null;
  last_retention_eval: {
    mode?: string;
    retention_score?: number;
    forgetting_loss_delta?: number;
    forgetting_acc_drop?: number;
    catastrophic_forgetting_detected?: boolean;
    passed?: boolean;
    evaluated_at?: string;
  } | null;
  honesty_guard: string;
}

export interface IntelligenceWorkflowOverview {
  ok: boolean;
  runs: IntelligenceWorkflowRun[];
  latest_run: IntelligenceWorkflowRun | null;
  learning_queue: {
    items: VerifiedLearningQueueItem[];
    verified_count: number;
    failure_cases_count: number;
    leakage_blocked_count: number;
    split_counts: {
      train: number;
      validation: number;
      unseen_test: number;
      blocked_quarantine: number;
    };
  };
  dataset_manifests: Array<{
    id: string;
    name: string;
    manifest_hash: string;
    total_records: number;
    train_count: number;
    val_count: number;
    test_count: number;
    leakage_detected: number;
    status: string;
    created_at: string;
  }>;
  native_model_status: NativeModelStatusSummary;
  source_separation: IntelligenceSourceSeparation;
}

export type LifecycleStage = 'TRAINING' | 'EVALUATION' | 'BACKUP' | 'RESTORE';

export type SelfRepairVerificationStatus = 'PASS' | 'FAIL' | 'BLOCKED' | 'UNVERIFIED' | 'NOT RUN';

export interface SelfRepairVerificationAttempt {
  parent_commit: string;
  child_commit: string;
  changed_files: string[];
  all_py_changed?: string[];
  verification: {
    verified: boolean;
    status: SelfRepairVerificationStatus;
    reason?: string;
    test_before_count: number;
    test_after_count: number;
    before_passed?: boolean;
    after_passed?: boolean;
    regression_detected?: boolean;
  };
}

export interface SelfRepairWorkspaceEnvironment {
  ok: boolean;
  ready: boolean;
  repo_path?: string;
  src_detected?: boolean;
  pythonpath_entries?: string[];
  venv_detected?: boolean;
  venv_path?: string | null;
  pyproject_present?: boolean;
  setup_py_present?: boolean;
  requirements_files?: string[];
  test_files_count?: number;
  impl_files_count?: number;
  sample_test_files?: string[];
  error?: string;
}

export interface SelfRepairCudaProbe {
  torch_installed: boolean;
  cuda_available: boolean;
  device_count: number;
  device_name: string | null;
  cuda_version: string | null;
  vram_total_mb: number | null;
  detail: string;
}

export interface SelfRepairPipelineRun {
  id: string;
  repo_path: string;
  repo_name: string;
  lifecycle_stage: LifecycleStage;
  commits_seen: number;
  candidate_commits: number;
  filtered_test_only_commits: number;
  test_before_count: number;
  test_after_count: number;
  verified_pairs_count: number;
  verification_status: SelfRepairVerificationStatus;
  backend: string;
  cuda_available: boolean;
  manifest_sha256: string | null;
  checkpoint_sha256: string | null;
  environment: Record<string, unknown>;
  attempts: SelfRepairVerificationAttempt[];
  training: Record<string, unknown>;
  security: {
    status: string;
    checks: Record<string, boolean>;
    requested_context: number;
    max_context: number;
    gpu_detail: string;
    read_only: boolean;
  };
  created_by: string;
  created_at: string;
}

export interface SelfRepairAuditLifecycleEvent {
  id: string;
  actor_email: string;
  action: string;
  target: string;
  outcome: string;
  lifecycle_stage: LifecycleStage;
  details: Record<string, unknown>;
  created_at: string;
}

export interface SelfRepairOverviewResponse {
  ok: boolean;
  lifecycle_filter: 'ALL' | LifecycleStage;
  summary: {
    total_runs: number;
    commits_seen: number;
    candidate_commits: number;
    filtered_test_only_commits: number;
    test_before_total: number;
    test_after_total: number;
    verified_pairs_total: number;
    pass_count: number;
    fail_count: number;
    blocked_count: number;
    unverified_count: number;
  };
  runs: SelfRepairPipelineRun[];
  latest_run: SelfRepairPipelineRun | null;
  workspace_environment: SelfRepairWorkspaceEnvironment;
  training_monitor: {
    active_backend: 'pytorch_cuda' | 'pure_python';
    fallback_to_cpu_allowed: boolean;
    cuda_probe: SelfRepairCudaProbe;
    native_status: NativeModelStatusSummary;
    checkpoints: Array<{
      id: string;
      version: number;
      dataset_id: string;
      vocab_size: number;
      train_loss: number;
      val_loss: number;
      perplexity: number;
      eval_accuracy: number | null;
      eval_status: string;
      weights_path: string;
      sha256: string | null;
      sha256_verified: boolean;
      weights_present: boolean;
      created_at: string;
    }>;
  };
  security_status: {
    status: string;
    checks: {
      pr_merged: boolean;
      training_ticket_present: boolean;
      admin_approved: boolean;
      context_within_governance: boolean;
      gpu_available: boolean;
      manifest_sha256_verified: boolean;
      leakage_detected: boolean;
    };
    requested_context: number;
    max_context: number;
    gpu_detail: string;
    tier2_secret_configured: boolean;
    read_only_web_governance: boolean;
  };
  audit_lifecycle: {
    counts: Record<LifecycleStage, number>;
    restricted_to_admin: boolean;
    events_by_stage: Record<LifecycleStage, SelfRepairAuditLifecycleEvent[]>;
  };
}

export type EvidenceTier =
  | 'DOCKER_VERIFIED'
  | 'HOST_EXECUTED'
  | 'UNVERIFIED'
  | 'BLOCKED';

export interface MinerSandboxAttempt {
  tier: string;
  status: string;
  reason: string;
}

export interface MinerSandboxStatus {
  ok: boolean;
  status: 'READY' | 'READY_FALLBACK' | 'BLOCKED' | string;
  reason: string;
  docker_bin?: string | null;
  docker_version?: string;
  bwrap_bin?: string | null;
  python_version?: string | null;
  pytest_version?: string | null;
  image?: string | null;
  network?: string;
  sandbox_type?: string;
  isolation_tier?: string | null;
  fallback_used?: boolean;
  fallback_allowed?: boolean;
  unsandboxed_host_fallback_allowed?: boolean;
  image_ref_warning?: string;
  attempts?: MinerSandboxAttempt[];
  remediation?: string[];
}

export interface EvidenceRecordCheck {
  id: string;
  label: string;
  provenance: string;
  exists: boolean;
  byte_size: number | null;
  computed_sha256: string | null;
  expected_sha256: string | null;
  sidecar_sha256: string | null;
  sidecar_present: boolean;
  sidecar_match: boolean | null;
  expected_match: boolean | null;
  status: 'VERIFIED' | 'MISMATCH' | 'BLOCKED' | 'UNVERIFIED';
  integrity_status?: EvidenceIntegrityStatus;
  tier: EvidenceTier;
  reason?: string;
  checked_at: string;
}

export interface MinerEvidenceTierSummary {
  docker_verified: number;
  host_executed: number;
  unverified: number;
  blocked: number;
  note: string;
}

export interface MinerSummaryResponse {
  ok: boolean;
  schema: string;
  checked_at: string;
  sandbox: {
    status: string;
    reason: string;
    isolation_tier: string | null;
    fallback_used: boolean;
    unsandboxed_host_fallback_allowed: boolean;
    network: string;
  };
  queue_counts: Record<string, number>;
  evidence_tiers: MinerEvidenceTierSummary;
  integrity_summary?: EvidenceIntegritySummary;
  connectors_summary?: {
    github_status: 'READY' | 'UNVERIFIED' | 'BLOCKED';
    drive_status: 'READY' | 'UNVERIFIED' | 'BLOCKED';
  };
  verification_policy: {
    docker_required_for_mining: boolean;
    unsandboxed_host_fallback_allowed: boolean;
    training_allowed: boolean;
    push_allowed: boolean;
    approval_gate_mutated: boolean;
  };
}

export interface MinerAdminStatusResponse {
  ok: boolean;
  schema?: string;
  checked_at?: string;
  status?: string;
  reason?: string;
  sandbox: MinerSandboxStatus;
  queue_counts?: Record<string, number>;
  checkpoints?: Array<{
    file_path?: string;
    sha256?: string;
    created_at?: string;
    [key: string]: unknown;
  }>;
  latest_manifest?: Record<string, unknown> | null;
  connectors?: {
    github?: {
      repo?: string;
      auth_token_configured?: boolean;
      mode?: string;
      push_allowed?: boolean;
    };
    google_drive?: {
      access_token_configured?: boolean;
      folder_id_valid?: boolean;
      mode?: string;
      status?: string;
      reason?: string;
    };
  };
  github_sync?: AdminGitSyncStatus | null;
  evidence_records?: EvidenceRecordCheck[];
  evidence_tiers?: MinerEvidenceTierSummary;
  verification_policy?: MinerSummaryResponse['verification_policy'];
}

export interface MinerPreflightResponse {
  ok: boolean;
  schema?: string;
  checked_at: string;
  read_only: boolean;
  miner_started: boolean;
  preflight_exit_code: number;
  sandbox: MinerSandboxStatus;
  connectors?: MinerAdminStatusResponse['connectors'];
}

export type EvidenceIntegrityStatus = 'MATCH' | 'MISMATCH' | 'MISSING' | 'UNVERIFIED';

export interface EvidenceIntegritySummary {
  match: number;
  mismatch: number;
  missing: number;
  unverified: number;
}

export interface ConnectorMetadataStatus {
  github: {
    repo: string;
    configured: boolean;
    mode: 'read_only_metadata_only';
    push_allowed: false;
    status: 'READY' | 'UNVERIFIED' | 'BLOCKED';
    reason: string;
    branch?: string | null;
    commit_sha?: string | null;
    sync_status?: string | null;
    remote_checked: boolean;
    remote_default_branch?: string | null;
    remote_pushed_at?: string | null;
    checked_at: string;
  };
  google_drive: {
    configured: boolean;
    mode: 'read_only_metadata_only';
    write_allowed: false;
    status: 'READY' | 'UNVERIFIED' | 'BLOCKED';
    reason: string;
    folder_id_present: boolean;
    checked_at: string;
  };
}

export interface EvidenceRecordDetailResponse {
  ok: boolean;
  read_only: true;
  record: EvidenceRecordCheck & {
    integrity_status: EvidenceIntegrityStatus;
    line_count: number;
    truncated: boolean;
    preview_bytes: number;
    content: string;
    environment: {
      node_version: string;
      platform: string;
      sandbox_isolation: 'docker_required_no_host_fallback';
    };
  };
}

export interface EvidenceRecordsListResponse {
  ok: boolean;
  read_only: true;
  checked_at: string;
  records: EvidenceRecordCheck[];
  integrity_summary: EvidenceIntegritySummary;
  evidence_tiers: MinerEvidenceTierSummary;
  verification_policy: MinerSummaryResponse['verification_policy'];
}

export interface SignedAuditExportResponse {
  schema: 'zyrquen.audit_bundle.v1';
  read_only: true;
  exported_at: string;
  exported_by: {
    user_id: string;
    role: UserRole;
  };
  policy: MinerSummaryResponse['verification_policy'];
  environment: {
    node_version: string;
    platform: string;
    sandbox_status: string;
    sandbox_reason: string;
    isolation_tier: string | null;
    unsandboxed_host_fallback_allowed: false;
  };
  evidence_tiers: MinerEvidenceTierSummary;
  integrity_summary: EvidenceIntegritySummary;
  records: EvidenceRecordCheck[];
  connectors_snapshot: ConnectorMetadataStatus;
  manifest_sha256: string;
  signature: {
    algorithm: 'HMAC-SHA256';
    value: string;
    key_scope: 'server_env_secret' | 'server_ephemeral_memory';
    verifiable_externally: boolean;
    note: string;
  };
}

export interface ConnectorMetadataSyncResponse {
  ok: boolean;
  read_only: true;
  checked_at: string;
  connectors: ConnectorMetadataStatus;
}

export interface EvidenceVerifyResponse {
  ok: boolean;
  checked_at: string;
  read_only: boolean;
  records: EvidenceRecordCheck[];
  integrity_summary?: EvidenceIntegritySummary;
}
