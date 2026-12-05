import type { AskOut, Cell } from '../api/types'
import { humanize } from './format'

/** The result-set fields a chart reads (an `AskOut` or a `QueryOut`). */
export type ChartData = Pick<AskOut, 'columns' | 'rows' | 'truncated' | 'row_count'>

/** A cell as an axis or bar label. */
export const labelOf = (v: Cell) => (v === null ? '–' : String(v))

export type ChartPlan =
  | { kind: 'figures'; items: { label: string; value: Cell }[] }
  | {
      kind: 'bars'
      labelCol: number
      valueCol: number
      /** Values are rates; `percent` says whether the raw numbers are already percent points. */
      isRate: boolean
      percent: boolean
    }
  | { kind: 'line'; xCol: number; yCol: number }
  | { kind: 'table' }

const RATE_RE = /(rate|pct|percent|ratio|share|precision)/i
const TIME_RE = /(date|month|week|day|hour|year|time)/i
const COUNT_RE = /(^|_)(count|total|n|txns|transactions|fraud_txns|labelled)(_|$)/i

const isNum = (v: Cell) => typeof v === 'number'

/** Which columns are numeric in every non-null row. */
function numericColumns(columns: string[], rows: Cell[][]): number[] {
  return columns
    .map((_, i) => i)
    .filter((i) => rows.length > 0 && rows.every((r) => r[i] === null || isNum(r[i])))
}

/**
 * Pick the hero visual for a result set (see frontend/agent-guide.md):
 * one row -> big figures; a time column with 3+ rows -> line; a label plus a number with 2+ rows
 * -> ranked bars (rates keep a base-rate line); otherwise the table.
 */
export function planChart(a: Pick<AskOut, 'columns' | 'rows'>): ChartPlan {
  const { columns, rows } = a
  if (rows.length === 0 || columns.length === 0) return { kind: 'table' }
  const nums = numericColumns(columns, rows)

  if (rows.length === 1 && nums.length > 0) {
    return {
      kind: 'figures',
      items: nums.map((i) => ({ label: humanize(columns[i]), value: rows[0][i] })),
    }
  }
  if (nums.length === 0 || rows.length < 2) return { kind: 'table' }

  const labelCol = columns.findIndex((_, i) => !nums.includes(i))
  const rateCol = nums.find((i) => RATE_RE.test(columns[i]))
  const timeCol = columns.findIndex((c, i) => TIME_RE.test(c) && (rows.length >= 3 || !nums.includes(i)))

  if (timeCol >= 0 && rows.length >= 3) {
    const y = rateCol ?? nums.find((i) => i !== timeCol)
    if (y !== undefined) return { kind: 'line', xCol: timeCol, yCol: y }
  }
  if (labelCol < 0 || rows.length > 40) return { kind: 'table' }

  if (rateCol !== undefined) {
    const col = columns[rateCol]
    const max = Math.max(...rows.map((r) => (r[rateCol] as number | null) ?? 0))
    const percent = /(pct|percent)/i.test(col) || max > 1
    return { kind: 'bars', labelCol, valueCol: rateCol, isRate: true, percent }
  }
  // Prefer a count-like numeric column; otherwise the last numeric one.
  const valueCol = nums.find((i) => COUNT_RE.test(columns[i])) ?? nums[nums.length - 1]
  return { kind: 'bars', labelCol, valueCol, isRate: false, percent: false }
}

/** A rate expressed as percent points for display. */
export function ratePoints(v: number, plan: { percent: boolean }): number {
  return plan.percent ? v : v * 100
}
