import { lazy, Suspense } from 'react'
import type { Cell } from '../api/types'
import { planChart, ratePoints, type ChartPlan } from '../lib/chart'
import { fmtCell, fmtInt, fmtPoints } from '../lib/format'
import { DataTable } from './DataTable'

interface Data {
  columns: string[]
  rows: Cell[][]
  truncated: boolean
  row_count: number
}

const MAX_BARS = 12

// Recharts is only needed for line charts, so it loads as its own chunk on first use.
const LineChartView = lazy(() => import('./LineChartView'))

const humanize = (c: string) => c.replace(/_/g, ' ')
const labelOf = (v: Cell) => (v === null ? '–' : String(v))

function fmtValue(v: number, plan: Extract<ChartPlan, { kind: 'bars' }>): string {
  if (plan.isRate) return fmtPoints(ratePoints(v, plan))
  return Number.isInteger(v) ? fmtInt(v) : String(v)
}

function Bars({ data, plan, caption, baseRate: baseFraction }: { data: Data; plan: Extract<ChartPlan, { kind: 'bars' }>; caption: string; baseRate?: number | null }) {
  const shown = data.rows.slice(0, MAX_BARS)
  const values = shown.map((r) => Number(r[plan.valueCol] ?? 0))
  const scaled = (v: number) => (plan.isRate ? ratePoints(v, plan) : v)
  const max = Math.max(...values.map(scaled), 0) || 1
  // The answer carries the overall labelled fraud rate as a fraction; the chart axis is percent points.
  const baseRate = plan.isRate && baseFraction != null && Number.isFinite(baseFraction) ? baseFraction * 100 : null
  const axisMax = baseRate !== null ? Math.max(max, baseRate) : max
  const summary = shown
    .slice(0, 4)
    .map((r, i) => `${labelOf(r[plan.labelCol])} ${fmtValue(values[i], plan)}`)
    .join(', ')

  return (
    <>
      <div
        role="img"
        aria-label={`Bar list: ${summary}${shown.length > 4 ? `, and ${shown.length - 4} more` : ''}.${baseRate !== null ? ` Base rate ${baseRate.toFixed(2)}%.` : ''}`}
        className="flex flex-col gap-1.5"
      >
        {shown.map((r, i) => {
          const top = i < 3
          const w = (scaled(values[i]) / axisMax) * 100
          return (
            <div
              key={i}
              aria-hidden="true"
              className="grid min-h-[30px] grid-cols-[minmax(110px,230px)_minmax(0,1fr)_64px] items-center gap-3.5 max-sm:grid-cols-[110px_minmax(0,1fr)_56px]"
            >
              <span className={`overflow-hidden text-ellipsis whitespace-nowrap text-sm ${top ? 'font-semibold text-ink' : 'text-ink2'}`}>
                {labelOf(r[plan.labelCol])}
              </span>
              <span className="relative h-[18px] border-l border-dashed border-ink3">
                <span
                  className={`absolute bottom-0 left-0 top-0 ${top ? 'bg-accent' : 'bg-mute'}`}
                  style={{ width: `${w}%` }}
                />
                {baseRate !== null && (
                  <span
                    className="absolute bottom-[-4px] top-[-4px] border-l border-dashed border-ink3"
                    style={{ left: `${(baseRate / axisMax) * 100}%` }}
                  />
                )}
              </span>
              <span className={`text-right font-mono text-[13px] ${top ? 'font-semibold text-ink' : 'text-ink2'}`}>
                {fmtValue(values[i], plan)}
              </span>
            </div>
          )
        })}
      </div>
      <p className="m-0 flex flex-wrap gap-x-5 gap-y-1 text-[12px] text-ink3">
        {baseRate !== null && <span>Dashed line: base rate {baseRate.toFixed(2)}% (all labelled transactions)</span>}
        <span>
          {data.row_count} rows · {data.truncated ? 'truncated' : 'not truncated'}
          {data.rows.length > MAX_BARS && ` · top ${MAX_BARS} shown`}
        </span>
        <span className="sr-only">{caption}</span>
      </p>
    </>
  )
}

/** The one hero visual of an answer, chosen by `planChart`. */
export function HeroChart({ data, title, baseRate }: { data: Data; title: string; baseRate?: number | null }) {
  const plan = planChart(data)
  return (
    <figure className="m-0 flex flex-col gap-3.5 border-y border-rule py-6">
      <figcaption className="flex flex-wrap justify-between gap-x-4 gap-y-1 text-[13px] text-ink2">
        <span className="font-semibold text-ink">{title}</span>
        <span>{plan.kind === 'bars' && plan.isRate ? 'Rates over labelled transactions' : data.columns.map(humanize).join(' · ')}</span>
      </figcaption>
      {plan.kind === 'figures' && (
        <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(min(200px,100%),1fr))] gap-6">
          {plan.items.map((it) => (
            <div key={it.label} className="flex flex-col">
              <dt className="text-[13px] text-ink2">{it.label}</dt>
              <dd className="m-0 font-serif text-[44px] font-medium leading-[1.1]">{fmtCell(it.value, it.label)}</dd>
            </div>
          ))}
        </dl>
      )}
      {plan.kind === 'bars' && <Bars data={data} plan={plan} caption={title} baseRate={baseRate} />}
      {plan.kind === 'line' && (
        <Suspense fallback={<div className="h-[260px] w-full" aria-busy="true" />}>
          <LineChartView data={data} plan={plan} />
        </Suspense>
      )}
      {plan.kind === 'table' && (
        <>
          <DataTable columns={data.columns} rows={data.rows.slice(0, 10)} />
          <p className="m-0 text-[12px] text-ink3">
            {data.rows.length > 10 ? `First 10 of ${fmtInt(data.row_count)} rows. See the Table tab under “Query details”.` : `${data.row_count} rows`}
            {data.truncated && ' · truncated'}
          </p>
        </>
      )}
    </figure>
  )
}
