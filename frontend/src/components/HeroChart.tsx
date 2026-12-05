import { useQuery } from '@tanstack/react-query'
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { api } from '../api/client'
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

/** Overall labelled fraud rate, in percent points, for the dashed base-rate line. */
function useBaseRate(enabled: boolean) {
  return useQuery({
    queryKey: ['base-rate'],
    enabled,
    staleTime: Infinity,
    retry: false,
    queryFn: async () => {
      const r = await api.query(
        'SELECT 100.0 * SUM(is_fraud) / COUNT(*) AS base_rate_pct FROM fraud_labels',
      )
      return Number(r.rows[0]?.[0])
    },
  })
}

const humanize = (c: string) => c.replace(/_/g, ' ')
const labelOf = (v: Cell) => (v === null ? '–' : String(v))

function fmtValue(v: number, plan: Extract<ChartPlan, { kind: 'bars' }>): string {
  if (plan.isRate) return fmtPoints(ratePoints(v, plan))
  return Number.isInteger(v) ? fmtInt(v) : String(v)
}

function Bars({ data, plan, caption }: { data: Data; plan: Extract<ChartPlan, { kind: 'bars' }>; caption: string }) {
  const base = useBaseRate(plan.isRate)
  const shown = data.rows.slice(0, MAX_BARS)
  const values = shown.map((r) => Number(r[plan.valueCol] ?? 0))
  const scaled = (v: number) => (plan.isRate ? ratePoints(v, plan) : v)
  const max = Math.max(...values.map(scaled), 0) || 1
  const baseRate = plan.isRate && base.data != null && Number.isFinite(base.data) ? base.data : null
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
        {baseRate !== null && <span>Dashed line: base rate {baseRate.toFixed(2)}%, too small to show as a bar</span>}
        <span>
          {data.row_count} rows · {data.truncated ? 'truncated' : 'not truncated'}
          {data.rows.length > MAX_BARS && ` · top ${MAX_BARS} shown`}
        </span>
        <span className="sr-only">{caption}</span>
      </p>
    </>
  )
}

function Line_({ data, plan }: { data: Data; plan: Extract<ChartPlan, { kind: 'line' }> }) {
  const points = data.rows.map((r) => ({ x: labelOf(r[plan.xCol]), y: Number(r[plan.yCol] ?? 0) }))
  return (
    <>
      <div
        role="img"
        aria-label={`Line chart of ${humanize(data.columns[plan.yCol])} by ${humanize(data.columns[plan.xCol])}, ${points.length} points, from ${points[0]?.y} to ${points[points.length - 1]?.y}.`}
        className="h-[260px] w-full"
      >
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <LineChart data={points} margin={{ top: 8, right: 16, bottom: 4, left: 0 }}>
            <CartesianGrid stroke="#D3D7CD" vertical={false} />
            <XAxis dataKey="x" tick={{ fontSize: 12, fill: '#46514B' }} stroke="#9AA39D" />
            <YAxis tick={{ fontSize: 12, fill: '#46514B' }} stroke="#9AA39D" width={56} />
            <Tooltip contentStyle={{ fontSize: 13, borderColor: '#D3D7CD' }} />
            <Line type="monotone" dataKey="y" name={humanize(data.columns[plan.yCol])} stroke="#0A6652" strokeWidth={2.5} dot={{ r: 3, fill: '#0A6652' }} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="m-0 text-[12px] text-ink3">{data.row_count} rows · {data.truncated ? 'truncated' : 'not truncated'}</p>
    </>
  )
}

/** The one hero visual of an answer, chosen by `planChart`. */
export function HeroChart({ data, title }: { data: Data; title: string }) {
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
      {plan.kind === 'bars' && <Bars data={data} plan={plan} caption={title} />}
      {plan.kind === 'line' && <Line_ data={data} plan={plan} />}
      {plan.kind === 'table' && (
        <>
          <DataTable columns={data.columns} rows={data.rows.slice(0, 10)} />
          <p className="m-0 text-[12px] text-ink3">
            {data.rows.length > 10 ? `First 10 of ${fmtInt(data.row_count)} rows. See the Table tab under “How I got this”.` : `${data.row_count} rows`}
            {data.truncated && ' · truncated'}
          </p>
        </>
      )}
    </figure>
  )
}
