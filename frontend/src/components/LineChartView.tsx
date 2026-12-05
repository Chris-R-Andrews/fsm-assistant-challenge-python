import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import type { Cell } from '../api/types'
import type { ChartPlan } from '../lib/chart'

interface Data {
  columns: string[]
  rows: Cell[][]
  truncated: boolean
  row_count: number
}

const humanize = (c: string) => c.replace(/_/g, ' ')
const labelOf = (v: Cell) => (v === null ? '–' : String(v))

/** Recharts line chart for a time series result. Loaded lazily by `HeroChart`. */
export default function LineChartView({ data, plan }: { data: Data; plan: Extract<ChartPlan, { kind: 'line' }> }) {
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
