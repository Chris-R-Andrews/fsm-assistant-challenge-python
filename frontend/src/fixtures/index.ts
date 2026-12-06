// API response fixtures, shaped exactly like the backend (see src/api/types.ts).
//
// CAPTURED = recorded from the real backend: `FSM_LLM_MODE=replay` against the real working DB
// (var/fsm.db), using the replay recordings of the time (captured before the demo set was
// recorded from Sonnet, so their model responses are hand-authored). The SQL and numbers are real.
// HAND-WRITTEN = built here because the backend cannot produce them in replay mode.
// Re-capture with scripts in frontend/agent-guide.md ("Re-capturing fixtures").

import type { AskOut, Health, Models, ProposeOut, QueryOut, ReplayQuestions, RuleEvaluation, Schema, Spend } from '../api/types'
import askClarify from './raw/ask_clarify.json'
import askHappy from './raw/ask_happy.json'
import askNoRecording from './raw/ask_no_recording.json'
import askRefused from './raw/ask_refused.json'
import askRepairGuard from './raw/ask_repair_guard.json'
import askRepairSqlite from './raw/ask_repair_sqlite.json'
import askUnanswerableRaw from './raw/ask_unanswerable.json'
import askExplainedRaw from './raw/ask_explained.json'
import askUnsafe from './raw/ask_unsafe.json'
import health from './raw/health.json'
import models from './raw/models.json'
import queryGuardRejected from './raw/query_guard_rejected.json'
import queryOk from './raw/query_ok.json'
import rulesEvaluate from './raw/rules_evaluate.json'
import rulesInvalid from './raw/rules_invalid.json'
import rulesPropose from './raw/rules_propose.json'
import rulesProposeRepair from './raw/rules_propose_repair.json'
import schema from './raw/schema.json'

const usage = {
  input_tokens: 510,
  output_tokens: 412,
  cache_creation_input_tokens: 0,
  cache_read_input_tokens: 2900,
  cost_usd: 0.018,
  calls: 2,
}

// ---- captured --------------------------------------------------------------------------------
/** CAPTURED. A replayed answer with an ordinary table result and its summary (demo recording). */
export const askReplayedTypes = askHappy as AskOut
/** CAPTURED. Repaired on attempt 2 after a guard rejection. */
export const askRepairedGuard = askRepairGuard as AskOut
/** CAPTURED. Repaired on attempt 2 after a SQLite error. */
export const askRepairedSqlite = askRepairSqlite as AskOut
/** CAPTURED. needs_clarification, with a question that enumerates options. */
export const askClarification = askClarify as AskOut
/** CAPTURED. unanswerable: the data has no chargeback records. */
export const askUnanswerable = askUnanswerableRaw as AskOut
/** CAPTURED. explained: a question about the method, answered with no SQL. */
export const askExplained = askExplainedRaw as AskOut
/** CAPTURED. Blocked by the guard on all 3 attempts (a DELETE). */
export const askGuardRejected = askUnsafe as AskOut
/** CAPTURED. Refused by the model. */
export const askRefusedOut = askRefused as AskOut
/** CAPTURED. 404 body in replay mode. */
export const errNoRecording = askNoRecording
/** CAPTURED. POST /api/query on a DELETE. */
export const errQueryGuard = queryGuardRejected
export const queryResult = queryOk as QueryOut
/** CAPTURED. Rule evaluation of the three-category MCC rule (numbers match the design board). */
export const ruleEvaluation = rulesEvaluate as RuleEvaluation
export const errInvalidRule = rulesInvalid
/** CAPTURED. A proposal with a score. */
export const proposal = rulesPropose as ProposeOut
/** CAPTURED. A proposal repaired after a label-leak rejection; low precision (1.6%) but it holds up. */
export const proposalRepaired = rulesProposeRepair as ProposeOut
export const healthReplay = health as Health
export const modelsOut = models as Models
export const schemaOut = schema as Schema

// ---- hand-written ----------------------------------------------------------------------------
export const healthLive: Health = { ...healthReplay, llm_mode: 'live' }
/** HAND-WRITTEN. All-time spend: the first live eval plus a few live answers. */
export const spendOut: Spend = {
  total_usd: 0.7312,
  app_usd: 0.0452,
  app_calls: 9,
  evals_usd: 0.686,
  eval_runs: 1,
  since: '2026-12-06T09:16:17+00:00',
}

/** HAND-WRITTEN. 503 body when no API key is set in live mode. */
export const errLlmUnavailable = {
  detail: { error: 'llm_unavailable', reason: 'ANTHROPIC_API_KEY is not set and no ant login was found.' },
}

/** HAND-WRITTEN (numbers from the design board). A rate question answered with a summary and assumptions. */
export const askRate: AskOut = {
  status: 'ok',
  question: 'Which merchant categories had the highest fraud rate in Jan–Jul 2019?',
  model: 'claude-sonnet-5-5',
  sql:
    'SELECT m.mcc, c.description, COUNT(*) AS labelled_txns, SUM(f.is_fraud) AS fraud_txns,\n' +
    '       ROUND(100.0 * SUM(f.is_fraud) / COUNT(*), 2) AS fraud_rate_pct\n' +
    'FROM transactions t JOIN fraud_labels f ON f.transaction_id = t.id\n' +
    'JOIN merchants m ON m.id = t.merchant_id JOIN mcc_codes c ON c.mcc = m.mcc\n' +
    "WHERE t.date >= '2019-01-01' AND t.date < '2019-08-01'\n" +
    'GROUP BY m.mcc, c.description HAVING SUM(f.is_fraud) >= 10 ORDER BY fraud_rate_pct DESC LIMIT 10',
  explanation: 'Fraud rate per merchant category over labelled transactions, Jan–Jul 2019.',
  assumptions: [
    'the window is Jan 1 – Jul 31, 2019',
    'fraud rate is fraud ÷ labelled transactions',
    'unlabelled transactions are excluded',
    'categories need at least 10 fraud cases',
  ],
  clarifying_question: null,
  missing: null,
  columns: ['mcc', 'description', 'labelled_txns', 'fraud_txns', 'fraud_rate_pct'],
  rows: [
    [5045, 'Computers, Computer Peripheral Equipment', 130, 26, 20.0],
    [5712, 'Furniture, Home Furnishings, and Equipment Stores', 166, 23, 13.86],
    [5094, 'Precious Stones and Metals', 231, 27, 11.69],
    [5932, 'Antique Shops', 272, 13, 4.78],
    [3389, 'Non-Precious Metal Services', 466, 18, 3.86],
    [3359, 'Non-Ferrous Metal Foundries', 401, 15, 3.74],
    [3509, 'Industrial Equipment and Supplies', 657, 19, 2.89],
    [3684, 'Semiconductors and Related Devices', 628, 14, 2.23],
    [3722, 'Passenger Railways', 602, 13, 2.16],
    [3504, 'Gardening Supplies', 584, 12, 2.05],
  ],
  row_count: 10,
  truncated: false,
  limit_added: false,
  query_ms: 410,
  summary:
    'Three categories stand far above the rest: computer equipment, furniture and precious metals have 12–20% fraud against a base rate of 0.17%. Together they hold 76 of the discovery window’s 928 fraud cases from only 527 labelled transactions.',
  // As the API's check reports it: the base rate and the sums are not in the rows.
  grounding: { checked: true, figures: 5, ungrounded: ['0.17', '76', '928', '527'] },
  attempts: [{ sql: 'SELECT …', error: null, stage: null }],
  error: null,
  refusal_category: null,
  usage,
  latency_ms: 4200,
  replayed: false,
  hand_authored: false,
  base_rate: 0.001727,
  discovery_base_rate: 0.001711,
  holdout_base_rate: 0.001839,
}

/** HAND-WRITTEN. `GET /api/replay/questions` in replay mode (tests/fixtures/llm and llm_demo). */
export const replayQuestions: ReplayQuestions = {
  questions: [
    'How many transactions are there of each type?',
    'What is the fraud rate by card brand?',
    'What is the median transaction amount by transaction type?',
    'Which merchant categories had the highest fraud rate in Jan–Jul 2019?',
  ],
}

/** HAND-WRITTEN. ok with zero rows. */
export const askNoRows: AskOut = {
  ...askRate,
  question: 'Online transactions over $1,000 that were fraud',
  sql: "SELECT t.id FROM transactions t JOIN fraud_labels f ON f.transaction_id = t.id WHERE t.transaction_type = 'Online Transaction' AND t.amount_usd_cents > 100000 AND f.is_fraud = 1 LIMIT 1000",
  explanation: 'Fraudulent online transactions above $1,000.',
  assumptions: ['$1,000 is 100000 cents'],
  columns: ['id'],
  rows: [],
  row_count: 0,
  summary: 'No rows matched. The $1,000 filter is not the cause: no labelled online transaction is fraud at any amount.',
  grounding: { checked: true, figures: 1, ungrounded: [] },
  query_ms: 3400,
  latency_ms: 3400,
}

/** HAND-WRITTEN. Changing an assumption re-asks and this comes back. */
export const askReasked: AskOut = {
  ...askRate,
  question: askRate.question,
  assumptions: ['the window is Aug 1 – Oct 31, 2019', ...askRate.assumptions.slice(1)],
  summary: 'Aug–Oct: the same three categories still lead, at 9–14% fraud.',
  grounding: { checked: true, figures: 1, ungrounded: [] },
}

/** HAND-WRITTEN (warnings and verdict as `rules.evaluate_rule` gives them). A rule that flags nothing. */
export const ruleFlagsNothing: RuleEvaluation = {
  ...ruleEvaluation,
  windows: ruleEvaluation.windows.map((w) => ({
    ...w, alerts: 0, labelled_alerts: 0, unlabelled_alerts: 0, fraud_caught: 0,
    precision: null, recall: 0, lift: null, alert_rate: 0, alerts_per_day: 0,
  })),
  sample_rows: [],
  warnings: [
    'The rule flags no transactions in the discovery window: nothing to measure.',
    'The rule flags no transactions in the holdout window: nothing to measure.',
  ],
  verdict: { holds: false, label: 'Does not hold up', reasons: ['No alerts in the holdout window.'] },
}

/** HAND-WRITTEN. A proposal that needs clarification. */
export const proposalClarify: ProposeOut = {
  ...proposal,
  status: 'needs_clarification',
  where_clause: null,
  rationale: '',
  evaluation: null,
  clarifying_question: 'Which transactions count as risky: large amounts, or specific merchants?',
}
