import type { RuleEvaluation, WindowScore } from '../api/types'
import { fmtPct, windowLabel } from './format'

export interface Verdict {
  holds: boolean
  discovery: WindowScore
  holdout: WindowScore
  /** Plain-language reason for the stamp. */
  headline: string
  /** The phrase to highlight inside `headline`. */
  key: string
}

/** Relative change thresholds for the headline wording. */
const MOVE = 0.1

function move(from: number | null, to: number | null): 'rose' | 'fell' | 'held' {
  if (from == null || to == null || from === 0) return 'held'
  const d = (to - from) / from
  return d > MOVE ? 'rose' : d < -MOVE ? 'fell' : 'held'
}

/**
 * "Holds up" when the holdout window keeps at least 80% of the discovery precision and recall
 * and still beats the base rate at least twofold; otherwise "Does not hold up". The holdout
 * months were never seen when the rule was drawn, so it is the honest number.
 */
export function judge(ev: RuleEvaluation): Verdict | null {
  const discovery = ev.windows.find((w) => w.name === 'discovery')
  const holdout = ev.windows.find((w) => w.name === 'holdout')
  if (!discovery || !holdout) return null
  const keeps = (a: number | null, b: number | null) => a != null && b != null && b >= 0.8 * a
  const holds =
    holdout.alerts > 0 &&
    holdout.fraud_caught > 0 &&
    keeps(discovery.precision, holdout.precision) &&
    keeps(discovery.recall, holdout.recall) &&
    (holdout.lift ?? 0) >= 2

  const label = windowLabel(holdout)
  if (holdout.alerts === 0) {
    return {
      holds: false,
      discovery,
      holdout,
      headline: `On ${label}, months it never saw, the rule raised no alerts.`,
      key: 'raised no alerts',
    }
  }
  const p = move(discovery.precision, holdout.precision)
  const r = move(discovery.recall, holdout.recall)
  const verb = (m: 'rose' | 'fell' | 'held') => (m === 'held' ? 'held at' : `${m} to`)
  const pTxt = `precision ${verb(p)} ${fmtPct(holdout.precision)}`
  const rTxt = `recall ${verb(r)} ${fmtPct(holdout.recall)}`
  const key = pTxt
  return {
    holds,
    discovery,
    holdout,
    headline: `On ${label}, months it never saw, ${pTxt} and ${rTxt}.`,
    key,
  }
}
