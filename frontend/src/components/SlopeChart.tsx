import type { WindowScore } from '../api/types'
import { fmtPct, windowLabel } from '../lib/format'

const X1 = 110
const X2 = 330
const BASE_Y = 214
const SPAN = 182

/** Discovery -> holdout slope chart for precision (accent) and recall (grey). Hand-drawn SVG. */
export function SlopeChart({ discovery, holdout }: { discovery: WindowScore; holdout: WindowScore }) {
  const p0 = discovery.precision ?? 0
  const p1 = holdout.precision ?? 0
  const r0 = discovery.recall ?? 0
  const r1 = holdout.recall ?? 0
  const max = Math.max(p0, p1, r0, r1, 0.0001)
  const y = (v: number) => BASE_Y - (v / max) * SPAN
  const baseY = Math.min(BASE_Y - 1, y(holdout.base_rate ?? 0))
  // Keep right-hand labels apart when precision and recall end close together.
  let yp = y(p1) + 4
  let yr = y(r1) + 4
  if (Math.abs(yp - yr) < 16) {
    if (yp <= yr) yr = yp + 16
    else yp = yr + 16
  }
  const dl = windowLabel(discovery)
  const hl = windowLabel(holdout)
  const label = `Slope chart. Precision goes from ${fmtPct(discovery.precision)} in discovery, ${dl}, to ${fmtPct(holdout.precision)} in holdout, ${hl}. Recall goes from ${fmtPct(discovery.recall)} to ${fmtPct(holdout.recall)}. Base rate is about ${fmtPct(holdout.base_rate)}.`

  return (
    <svg viewBox="0 0 480 250" role="img" aria-label={label} className="h-auto w-full font-sans">
      <line x1={X1} y1={20} x2={X1} y2={216} stroke="#D3D7CD" />
      <line x1={X2} y1={20} x2={X2} y2={216} stroke="#D3D7CD" />
      <line x1={X1} y1={baseY} x2={X2} y2={baseY} stroke="#5A655F" strokeDasharray="3 3" />
      <text x={220} y={baseY - 7} textAnchor="middle" fontSize={11} fill="#5A655F">
        base rate ≈ {fmtPct(holdout.base_rate)}
      </text>

      <line x1={X1} y1={y(p0)} x2={X2} y2={y(p1)} stroke="#0A6652" strokeWidth={3} />
      <circle cx={X1} cy={y(p0)} r={5} fill="#0A6652" />
      <circle cx={X2} cy={y(p1)} r={5} fill="#0A6652" />
      <text x={X1 - 12} y={y(p0) + 4} textAnchor="end" fontSize={13} fill="#17201C" fontWeight={600}>{fmtPct(discovery.precision)}</text>
      <text x={X2 + 12} y={yp} fontSize={13} fill="#17201C" fontWeight={600}>{fmtPct(holdout.precision)} precision</text>

      <line x1={X1} y1={y(r0)} x2={X2} y2={y(r1)} stroke="#87918A" strokeWidth={3} />
      <circle cx={X1} cy={y(r0)} r={5} fill="#87918A" />
      <circle cx={X2} cy={y(r1)} r={5} fill="#87918A" />
      <text x={X1 - 12} y={y(r0) + 4} textAnchor="end" fontSize={13} fill="#46514B">{fmtPct(discovery.recall)}</text>
      <text x={X2 + 12} y={yr} fontSize={13} fill="#46514B">{fmtPct(holdout.recall)} recall</text>

      <text x={X1} y={240} textAnchor="middle" fontSize={12} fill="#46514B">Discovery · {dl}</text>
      <text x={X2} y={240} textAnchor="middle" fontSize={12} fill="#17201C" fontWeight={600}>Holdout · {hl}</text>
    </svg>
  )
}
