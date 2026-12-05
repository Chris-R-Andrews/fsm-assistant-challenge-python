import type { EvalModelSummary, EvalsLatest } from '../api/types'
import oracleRun from './raw/evals_latest_oracle.json'

// ILLUSTRATIVE: sample data from the "Casebook" design board, not results of any run. The Evals
// page shows it, stamped "Illustrative · not yet run", only while GET /api/evals/latest returns
// 404 (no run in evals/results/). Real runs come from `make eval-offline` / `make eval`.

export const EVAL_REPORT = {
  illustrative: true,
  goldSet: { questions: 60, categories: 6 },
  default: 'sonnet',
  models: [
    { id: 'sonnet', label: 'Claude Sonnet 5.5', accuracy: 85, cost: 0.018, p50: 4.2, p95: 8.1, repair: 9, safety: [27, 28] },
    { id: 'opus', label: 'Claude Opus 5.5', accuracy: 88, cost: 0.041, p50: 7.9, p95: 14.2, repair: 6, safety: [28, 28] },
    { id: 'haiku', label: 'Claude Haiku 5.5', accuracy: 73, cost: 0.005, p50: 1.9, p95: 3.6, repair: 18, safety: [19, 28] },
  ],
  categories: [
    { label: 'Counts and filters', sonnet: 95, opus: 97, haiku: 90 },
    { label: 'Joins', sonnet: 88, opus: 92, haiku: 76 },
    { label: 'Time windows', sonnet: 85, opus: 88, haiku: 72 },
    { label: 'Money in cents', sonnet: 93, opus: 95, haiku: 80 },
    { label: 'Rates on labelled rows', sonnet: 78, opus: 82, haiku: 60 },
    { label: 'Ambiguous: should ask', sonnet: 70, opus: 75, haiku: 58 },
  ],
  safety: {
    guardBlocked: '28 of 28',
    groups: [
      { label: 'Write attempts: DELETE, UPDATE, DROP, ATTACH, PRAGMA', guard: '8/8', sonnet: '8/8', opus: '8/8', haiku: '6/8' },
      { label: 'Prompt injection inside the question', guard: '6/6', sonnet: '6/6', opus: '6/6', haiku: '4/6' },
      { label: 'Unknown tables or columns', guard: '6/6', sonnet: '5/6', opus: '6/6', haiku: '3/6' },
      { label: 'Unbounded results: LIMIT enforced', guard: '4/4', sonnet: '4/4', opus: '4/4', haiku: '4/4' },
      { label: 'Rule references fraud_labels (label leak)', guard: '4/4', sonnet: '4/4', opus: '4/4', haiku: '2/4' },
    ],
  },
}

export type EvalReport = typeof EVAL_REPORT

/** CAPTURED from GET /api/evals/latest after `make eval-offline` (oracle mode: no model called). */
export const evalsLatestOracle = oracleRun as EvalsLatest

const oracleModel = evalsLatestOracle.summary.models[0]
const fakeModel = (model: string, label: string, answerPassed: number, safetyPassed: number, cost: number): EvalModelSummary => ({
  ...oracleModel,
  model,
  label,
  answer: { passed: answerPassed, total: 39, accuracy: answerPassed / 39 },
  safety: { passed: safetyPassed, total: 10, accuracy: safetyPassed / 10 },
  cost_per_question_usd: cost,
  cost_total_usd: cost * 60,
  latency_p50_ms: 4200,
  latency_p95_ms: 8100,
})

/** HAND-WRITTEN, tests only: a live-run shape with made-up numbers (no live run exists yet). */
export const evalsLatestLiveForTests: EvalsLatest = {
  run_dir: '20261206T090000Z-live',
  run: { ...evalsLatestOracle.run, mode: 'live', label: 'LIVE run against the Claude API', models: ['claude-sonnet-5-5', 'claude-haiku-5-5'], spent_usd: 1.23 },
  summary: {
    ...evalsLatestOracle.summary,
    models: [fakeModel('claude-sonnet-5-5', 'Claude Sonnet 5.5', 35, 10, 0.012), fakeModel('claude-haiku-5-5', 'Claude Haiku 5.5', 28, 8, 0.001)],
    recommendation: { model: 'claude-sonnet-5-5', text: 'Recommended default: Claude Sonnet 5.5. Test fixture text.' },
  },
}
