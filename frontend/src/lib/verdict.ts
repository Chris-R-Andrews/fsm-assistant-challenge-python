import type { RuleEvaluation, Verdict as ApiVerdict, WindowScore } from '../api/types'
import { fmtPct, windowLabel } from './format'

/** The API's verdict with the windows it judged and the headline sentence for the page. */
export interface Verdict extends ApiVerdict {
  discovery: WindowScore
  holdout: WindowScore
  /** One-line reason for the stamp. */
  headline: string
  /** The phrase to highlight inside `headline`. */
  key: string
}

/** The scored window of that name, if the evaluation has it. */
export const windowOf = (windows: WindowScore[], name: WindowScore['name']) =>
  windows.find((w) => w.name === name)

/** Relative change thresholds for the headline wording. */
const MOVE = 0.1

function move(from: number | null, to: number | null): 'rose' | 'fell' | 'held' {
  if (from == null || to == null || from === 0) return 'held'
  const d = (to - from) / from
  return d > MOVE ? 'rose' : d < -MOVE ? 'fell' : 'held'
}

/**
 * The stamp is the API's verdict (`rules.judge` in the core: the holdout keeps 80% of the
 * discovery precision and recall and lift stays at least 2×); this adds the headline sentence.
 * The holdout months were never seen when the rule was drawn, so they are the honest number.
 */
export function judge(ev: RuleEvaluation): Verdict | null {
  const discovery = windowOf(ev.windows, 'discovery')
  const holdout = windowOf(ev.windows, 'holdout')
  if (!discovery || !holdout || !ev.verdict) return null
  const verb = (m: 'rose' | 'fell' | 'held') => (m === 'held' ? 'held at' : `${m} to`)
  const pTxt = `precision ${verb(move(discovery.precision, holdout.precision))} ${fmtPct(holdout.precision)}`
  const rTxt = `recall ${verb(move(discovery.recall, holdout.recall))} ${fmtPct(holdout.recall)}`
  const [rest, key] = holdout.alerts === 0 ? ['no alerts raised', 'no alerts raised'] : [`${pTxt} and ${rTxt}`, pTxt]
  return { ...ev.verdict, discovery, holdout, headline: `Holdout window (${windowLabel(holdout)}): ${rest}.`, key }
}
