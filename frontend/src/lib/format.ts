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

export function escapeRegex(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}
