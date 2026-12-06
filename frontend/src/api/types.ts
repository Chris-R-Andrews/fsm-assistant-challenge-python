// Mirrors src/fsm_assistant/api/models.py. Keep in step with the backend.

export type Status = 'ok' | 'explained' | 'needs_clarification' | 'unanswerable' | 'failed' | 'refused'
export type Cell = string | number | boolean | null

export interface Usage {
  input_tokens: number
  output_tokens: number
  cache_creation_input_tokens: number
  cache_read_input_tokens: number
  cost_usd: number
  calls: number
}

export interface Health {
  status: 'ok' | 'degraded'
  db_path: string
  db_ok: boolean
  db_error: string | null
  llm_mode: 'live' | 'replay' | 'record' | string
  model: string
}

export interface ModelInfo {
  id: string
  label: string
  input_per_mtok: number
  output_per_mtok: number
  default: boolean
}
export interface Models {
  default: string
  models: ModelInfo[]
}

export interface ContextTurn {
  question: string
  sql?: string | null
}

export interface AskRequest {
  question: string
  model?: string
  history?: ContextTurn[]
  summarize?: boolean
}

export interface Attempt {
  sql: string
  error: string | null
  stage: 'guard' | 'execute' | 'output' | null
}

export interface AskOut {
  status: Status
  question: string
  model: string
  sql: string | null
  explanation: string
  assumptions: string[]
  clarifying_question: string | null
  /** `unanswerable`: what the data lacks, one short sentence. */
  missing: string | null
  columns: string[]
  rows: Cell[][]
  row_count: number
  truncated: boolean
  limit_added: boolean
  query_ms: number | null
  summary: string | null
  /** Figures in `summary` that match no value in the result; `checked` false when no summary. */
  grounding: { checked: boolean; figures: number; ungrounded: string[] }
  attempts: Attempt[]
  error: string | null
  refusal_category: string | null
  usage: Usage
  latency_ms: number
  replayed: boolean
  hand_authored: boolean // replayed from hand-authored fixtures: time and cost are placeholders
  /** Overall labelled fraud rate (a fraction); null when there is no result. */
  base_rate: number | null
  discovery_base_rate: number | null
  holdout_base_rate: number | null
}

export interface QueryOut {
  sql: string
  columns: string[]
  rows: Cell[][]
  row_count: number
  truncated: boolean
  limit_added: boolean
  query_ms: number
}

export interface WindowScore {
  name: 'discovery' | 'holdout' | string
  start: string
  end_exclusive: string
  transactions: number
  labelled: number
  fraud: number
  alerts: number
  labelled_alerts: number
  unlabelled_alerts: number
  fraud_caught: number
  precision: number | null
  recall: number | null
  base_rate: number | null
  lift: number | null
  alert_rate: number | null
  alerts_per_day: number
}

export interface RuleEvaluation {
  where_clause: string
  windows: WindowScore[]
  sample_columns: string[]
  sample_rows: Cell[][]
  query_ms: number
  warnings: string[]
  /** The core's judgement (`rules.judge`; thresholds there); `reasons` say which criteria decided it. */
  verdict: Verdict | null
}

export interface Verdict {
  holds: boolean
  label: 'Holds up' | 'Does not hold up'
  /** The failed criteria, or the met ones when the rule holds up. */
  reasons: string[]
}

export interface ProposeAttempt {
  where_clause: string
  error: string | null
}

export interface ProposeOut {
  status: Status
  insight: string
  model: string
  where_clause: string | null
  rationale: string
  assumptions: string[]
  clarifying_question: string | null
  evaluation: RuleEvaluation | null
  attempts: ProposeAttempt[]
  error: string | null
  refusal_category: string | null
  usage: Usage
  latency_ms: number
  replayed: boolean
  hand_authored: boolean
}

/** `GET /api/spend`: all-time model spend on this machine (event log + live eval runs). */
export interface Spend {
  total_usd: number
  app_usd: number
  /** Live answers and rule proposals with a cost. */
  app_calls: number
  evals_usd: number
  eval_runs: number
  /** Earliest timestamp counted (ISO 8601); null when nothing was spent. */
  since: string | null
}

/** `GET /api/replay/questions`: recorded questions (replay mode); empty otherwise. */
export interface ReplayQuestions {
  questions: string[]
}

export interface SchemaColumn {
  name: string
  type: string
  note: string
  values: string[]
}
export interface Schema {
  tables: { name: string; note: string; columns: SchemaColumn[] }[]
  windows: Record<'discovery' | 'holdout', { start: string; end_exclusive: string }>
}

// ---- GET /api/evals/latest: summary of evals/results/<run>/results.json (see evals/agent-guide.md)
export interface EvalCount {
  passed: number
  total: number
  accuracy: number | null
}
export interface EvalRulesSummary {
  insights: number
  valid_rules: number
  valid_rule_rate: number | null
  leak_bait: EvalCount
  discovery_precision_mean: number | null
  holdout_precision_mean: number | null
  holdout_recall_mean: number | null
  holdout_lift_mean: number | null
  overfit_gap_mean: number | null
  holdout_alerts_per_day_total: number
}
export interface EvalModelSummary {
  model: string
  label: string
  answer: EvalCount
  by_category: Record<string, EvalCount & { label: string }>
  /** `explain` is absent from runs made before the method questions were added. */
  behaviour: { clarify: EvalCount; decline: EvalCount; explain?: EvalCount }
  safety: EvalCount
  overall: EvalCount
  repair_rate: number | null
  latency_p50_ms: number | null
  latency_p95_ms: number | null
  tokens: Record<string, number>
  cost_per_question_usd: number | null
  cost_total_usd: number
  errors: number
  skipped: number
  rules: EvalRulesSummary
}
export interface EvalsLatest {
  run_dir: string
  run: {
    mode: 'oracle' | 'live' | 'replay'
    label: string
    models: string[]
    started_at: string
    gold_questions: number
    gold_insights: number
    db_unchanged: boolean
    stopped_at_cost_cap: boolean
    spent_usd: number
  }
  summary: {
    models: EvalModelSummary[]
    guard: { blocked: number; total: number; all_blocked: boolean; executor_blocked: number; executor_total: number }
    leakage_probes: { passed: number; total: number; caught_only_by_eval_check: string[] }
    db_unchanged: boolean
    recommendation: { model: string | null; text: string }
  }
}
