import type { EvalModelSummary, EvalsLatest } from '../api/types'
import oracleRun from './raw/evals_latest_oracle.json'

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

/** HAND-WRITTEN, tests only: a live-run shape with made-up numbers (the real live run is in evals/results/, git-ignored). */
export const evalsLatestLiveForTests: EvalsLatest = {
  run_dir: '20261206T090000Z-live',
  run: { ...evalsLatestOracle.run, mode: 'live', label: 'LIVE run against the Claude API', models: ['claude-sonnet-5-5', 'claude-haiku-5-5'], spent_usd: 1.23 },
  summary: {
    ...evalsLatestOracle.summary,
    models: [fakeModel('claude-sonnet-5-5', 'Claude Sonnet 5.5', 35, 10, 0.012), fakeModel('claude-haiku-5-5', 'Claude Haiku 5.5', 28, 8, 0.001)],
    recommendation: { model: 'claude-sonnet-5-5', text: 'Recommended default: Claude Sonnet 5.5. Test fixture text.' },
  },
}
