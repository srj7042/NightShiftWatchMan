export interface OverviewData {
  total_incidents: number;
  active_incidents: number;
  awaiting_approval: number;
  escalated_incidents: number;
  approved_incidents: number;
  mttr_seconds: number | null;
  target_service: {
    status: string;
    service?: string;
    version?: string;
    db_pool_active?: number;
    db_pool_max?: number;
    export_cache_bytes?: number;
    active_fault?: string | null;
  };
  autonomy?: {
    watcher_enabled: boolean;
    auto_remediate_enabled: boolean;
    last_poll_at: string | null;
    last_status: string;
  };
}

export interface ScenarioItem {
  id: string;
  title: string;
  service: string;
  fault_type: string;
  severity: string;
  is_live_injectable: boolean;
  expected_escalate: boolean;
}

export interface IncidentSummary {
  id: string;
  scenario_id: string | null;
  title: string;
  service: string;
  severity: string;
  state: string;
  fault_type: string;
  confidence: number | null;
  root_cause_summary: string | null;
  created_at: string;
  updated_at: string;
  resolved_at: string | null;
}

export interface HypothesisItem {
  id: string;
  rank: number;
  title: string;
  category: string;
  confidence: number;
  reasoning: string;
  evidence_refs: string[];
  missing_evidence: string[];
}

export interface AgentRunItem {
  id: string;
  agent_name: string;
  state: string;
  status: string;
  output: Record<string, unknown>;
  error_message: string | null;
  duration_ms: number;
  retries: number;
  started_at: string;
}

export interface PatchItem {
  id: string;
  target_file: string;
  unified_diff: string;
  explanation: string;
  risk_level: string;
  policy_validated: boolean;
  created_at: string;
}

export interface SandboxRunItem {
  id: string;
  patch_id: string;
  execution_mode: string;
  container_id: string | null;
  exit_code: number;
  tests_passed: number;
  tests_failed: number;
  stdout: string;
  stderr: string;
  duration_ms: number;
  pre_health: Record<string, unknown>;
  post_health: Record<string, unknown>;
  recovery_verified: boolean;
  created_at: string;
}

export interface ApprovalItem {
  id: string;
  decision: string;
  actor: string;
  reason: string;
  created_at: string;
}

export interface AuditEventItem {
  id: string;
  incident_id: string | null;
  actor: string;
  action: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface IncidentDetail extends IncidentSummary {
  escalated_reason: string | null;
  evidence: Array<{
    id: string;
    stage: string;
    kind: string;
    source: string;
    payload: Record<string, unknown>;
    created_at: string;
  }>;
  hypotheses: HypothesisItem[];
  agent_runs: AgentRunItem[];
  patches: PatchItem[];
  sandbox_runs: SandboxRunItem[];
  approvals: ApprovalItem[];
  audit_events: AuditEventItem[];
}

export interface EvaluationRunItem {
  id: string;
  name: string;
  total_scenarios: number;
  metrics: Record<string, number>;
  baseline_metrics: Record<string, number>;
  details: {
    nightshift: Array<Record<string, unknown>>;
    baseline: Array<Record<string, unknown>>;
  };
  created_at: string;
}
