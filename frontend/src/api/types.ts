// Mirrors src/fsm_assistant/api/models.py. Keep in step with the backend.

export type Status = 'ok' | 'needs_clarification' | 'failed' | 'refused'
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
  columns: string[]
  rows: Cell[][]
  row_count: number
  truncated: boolean
  limit_added: boolean
  query_ms: number | null
  summary: string | null
  attempts: Attempt[]
  error: string | null
  refusal_category: string | null
  usage: Usage
  latency_ms: number
  replayed: boolean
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
}

/** `GET /api/replay/questions`: recorded questions (replay mode); empty otherwise. */
export interface ReplayQuestions {
  questions: string[]
}

/** Body of every 4xx/5xx from the API (FastAPI 422s keep their own shape; see ApiError). */
export interface ErrorDetail {
  error: string
  reason: string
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
