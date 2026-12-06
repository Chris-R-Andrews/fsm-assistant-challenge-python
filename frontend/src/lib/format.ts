import type { Cell, WindowScore } from '../api/types'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export const fmtInt = (n: number) => n.toLocaleString('en-US')

/**
 * Decimals for a percentage: 1 at 1% and above, 2 below it. Fraud rates here sit around 0.2%,
 * so one decimal would show 0.33% and 0.19% as "0.3%" and "0.2%" and hide the difference.
 */
export const pctDigits = (points: number) => (points !== 0 && Math.abs(points) < 1 ? 2 : 1)

/** Percent points -> "0.33%" / "18.7%". */
export const fmtPoints = (points: number) => `${points.toFixed(pctDigits(points))}%`

/** 0.1869 -> "18.7%", 0.0033 -> "0.33%" (input is a fraction). */
export function fmtPct(fraction: number | null | undefined, digits?: number): string {
  if (fraction == null) return 'n/a'
  const points = fraction * 100
  return digits === undefined ? fmtPoints(points) : `${points.toFixed(digits)}%`
}

export function fmtSeconds(ms: number | null | undefined): string {
  if (ms == null) return 'n/a'
  if (ms < 100) return `${Math.round(ms)} ms`
  return `${(ms / 1000).toFixed(1)} s`
}

export function fmtCost(usd: number): string {
  if (usd === 0) return '$0.00'
  return usd < 0.1 ? `$${usd.toFixed(3)}` : `$${usd.toFixed(2)}`
}

export function fmtCell(v: Cell, column?: string): string {
  if (v === null) return '–'
  if (typeof v === 'number') {
    if (Number.isInteger(v)) {
      return column && /(^|_)(id|mcc|year|zip|card)(_|$)/i.test(column) ? String(v) : fmtInt(v)
    }
    return String(v)
  }
  return String(v)
}

/** "2019-08-01" + "2019-11-01" (exclusive) -> "Aug–Oct". */
export function windowLabel(w: Pick<WindowScore, 'start' | 'end_exclusive'>): string {
  const s = new Date(`${w.start}T00:00:00Z`)
  const e = new Date(`${w.end_exclusive}T00:00:00Z`)
  e.setUTCDate(e.getUTCDate() - 1)
  const a = MONTHS[s.getUTCMonth()]
  const b = MONTHS[e.getUTCMonth()]
  return a === b ? a : `${a}–${b}`
}

/** "2019-01-01" + "2019-08-01" (exclusive) -> "Jan–Jul 2019" (years on both ends if they differ). */
export function windowLabelYear(w: Pick<WindowScore, 'start' | 'end_exclusive'>): string {
  const last = new Date(`${w.end_exclusive}T00:00:00Z`)
  last.setUTCDate(last.getUTCDate() - 1)
  const y0 = w.start.slice(0, 4)
  const y1 = String(last.getUTCFullYear())
  if (y0 === y1) return `${windowLabel(w)} ${y0}`
  const m0 = MONTHS[Number(w.start.slice(5, 7)) - 1]
  return `${m0} ${y0}–${MONTHS[last.getUTCMonth()]} ${y1}`
}

/** "fraud_rate" -> "fraud rate". */
export const humanize = (s: string) => s.replace(/_/g, ' ')

/** `plural(1, 'row')` -> "1 row", `plural(3, 'row')` -> "3 rows". */
export const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? '' : 's'}`

/** Lift as a multiple: 4.21 -> "4×" (or "4.2×" with `digits` 1); null -> "n/a". */
export const fmtLift = (n: number | null, digits = 0) => (n == null ? 'n/a' : `${n.toFixed(digits)}×`)

/** Alerts per day: whole numbers from 10 up, else one decimal without a trailing ".0" (2.5, 3). */
export const fmtPerDay = (n: number) => (n >= 10 ? String(Math.round(n)) : n.toFixed(1).replace(/\.0$/, ''))

/** "6 Dec" */
export const fmtDay = (ms: number) => new Date(ms).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

/** "6 Dec, 14:02" */
export const fmtStamp = (ms: number) =>
  `${fmtDay(ms)}, ${new Date(ms).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit', hour12: false })}`
