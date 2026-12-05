import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { api } from '../api/client'
import type { EvalCount, EvalsLatest } from '../api/types'
import { btnPrimary } from '../components/ui'
import { EVAL_REPORT as R } from '../fixtures/evals'
import { fmtPct, fmtSeconds } from '../lib/format'
import { splitFinding } from '../lib/text'

// ---- dot plot (one row per category, one mark per model) -----------------------------------

type PlotRow = { label: string; values: (number | null)[] }

const X_LEFT = 250
const X_RIGHT = 720

function Mark({ i, x, y }: { i: number; x: number; y: number }) {
  if (i === 0) return <circle cx={x} cy={y} r={7} fill="#0A6652" />
  if (i === 1) return <path d={`M${x} ${y - 7} L${x + 7} ${y} L${x} ${y + 7} L${x - 7} ${y} Z`} fill="#FFFFFF" stroke="#17201C" strokeWidth={1.75} />
  if (i === 2) return <rect x={x - 5.5} y={y - 5.5} width={11} height={11} fill="#87918A" />
  return <circle cx={x} cy={y} r={6} fill="#FFFFFF" stroke="#46514B" strokeWidth={1.5} />
}

function LegendMark({ i }: { i: number }) {
  return (
    <svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true">
      <Mark i={i} x={7} y={7} />
    </svg>
  )
}

function DotPlot({ series, rows }: { series: string[]; rows: PlotRow[] }) {
  const all = rows.flatMap((r) => r.values).filter((v): v is number => v !== null)
  const lo = Math.min(50, Math.floor(Math.min(100, ...all) / 10) * 10)
  const ticks = Array.from({ length: (100 - lo) / 10 + 1 }, (_, i) => lo + i * 10)
  const x = (v: number) => X_LEFT + ((v - lo) / (100 - lo)) * (X_RIGHT - X_LEFT)
  const height = 48 + rows.length * 46
  const aria =
    `Dot plot of accuracy by category for ${series.length} model${series.length === 1 ? '' : 's'}. ` +
    rows.map((r) => `${r.label}: ${series.map((s, i) => `${s} ${r.values[i] ?? 'n/a'}`).join(', ')}.`).join(' ')
  return (
    <svg viewBox={`0 0 760 ${height + 30}`} role="img" aria-label={aria} className="h-auto w-full font-sans">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={x(t)} y1={24} x2={x(t)} y2={height} stroke="#D3D7CD" />
          <text x={x(t)} y={height + 18} textAnchor="middle" fontSize={12} fill="#46514B">{t}%</text>
        </g>
      ))}
      {rows.map((r, row) => {
        const cy = 48 + row * 46
        const vals = r.values.filter((v): v is number => v !== null)
        if (vals.length === 0) return null
        return (
          <g key={r.label}>
            <text x={0} y={cy + 5} fontSize={14} fill="#17201C">{r.label}</text>
            <line x1={x(Math.min(...vals))} y1={cy} x2={x(Math.max(...vals))} y2={cy} stroke="#B9BFB4" strokeWidth={2} />
            {/* Draw the first series last so the default model sits on top. */}
            {r.values.map((v, i) => ({ v, i })).reverse().map(({ v, i }) => (v === null ? null : <Mark key={i} i={i} x={x(v)} y={cy} />))}
            {r.values[0] !== null && (
              <text x={x(r.values[0])} y={cy - 13} textAnchor="middle" fontSize={12} fontWeight={600} fill="#0A6652">{r.values[0]}</text>
            )}
          </g>
        )
      })}
    </svg>
  )
}

const Legend = ({ series }: { series: string[] }) => (
  <span className="flex flex-wrap gap-x-[18px] gap-y-1.5 text-[13px] text-[#2E3833]">
    {series.map((s, i) => (
      <span key={s} className="inline-flex items-center gap-1.5"><LegendMark i={i} />{s}</span>
    ))}
  </span>
)

// ---- shared bits ---------------------------------------------------------------------------

const frac = (c: EvalCount) => `${c.passed} / ${c.total}`

const stampDashed = 'inline-flex items-center gap-1.5 rounded-sm border-[1.5px] border-dashed border-plum px-2.5 py-1 text-xs font-bold uppercase tracking-[0.08em] text-plum'
const stampSolid = 'inline-flex items-center gap-1.5 rounded-sm border-[1.5px] border-accent px-2.5 py-1 text-xs font-bold uppercase tracking-[0.08em] text-accent'
const h1 = 'm-0 font-serif text-[40px] font-normal leading-[1.2] tracking-[-0.02em] [text-wrap:pretty] max-sm:text-[30px]'

function Table({ head, children }: { head: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-ink">
            {head.map((h, i) => (
              <th key={h} scope="col" className={`px-3 py-2.5 font-semibold ${i === 0 ? 'pl-0 text-left' : 'text-right'}`}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="whitespace-nowrap font-mono text-[13px]">{children}</tbody>
      </table>
    </div>
  )
}

const RunButton = ({ note }: { note: ReactNode }) => (
  <div className="flex flex-wrap items-center gap-3">
    <button type="button" disabled title="Runs from the command line" className={btnPrimary}>
      Run eval
    </button>
    <span className="text-[13px] text-ink3">{note}</span>
  </div>
)

// ---- a real run (GET /api/evals/latest) -----------------------------------------------------

function RunReport({ data }: { data: EvalsLatest }) {
  const { run, summary: s } = data
  const models = s.models
  const oracle = run.mode === 'oracle'
  const date = run.started_at.slice(0, 10)
  const cats = Object.entries(models[0]?.by_category ?? {})
  const series = models.map((m) => m.label)
  const rows = cats.map(([key, c]) => ({
    label: c.label,
    values: models.map((m) => (m.by_category[key]?.accuracy == null ? null : Math.round(m.by_category[key].accuracy! * 100))),
  }))
  const answer = models[0]?.answer
  const [headline, rest] = oracle
    ? [`Pipeline check: ${answer ? frac(answer).replace(' / ', ' of ') : '0 of 0'} answerable questions match the reference.`, s.recommendation.text]
    : splitFinding(s.recommendation.text)
  const stamp = oracle ? 'Oracle run · no model called' : run.mode === 'replay' ? `Replay of a live run · ${date}` : `Live run · ${date}`
  const ruleModels = models.filter((m) => m.rules.insights > 0 || m.rules.leak_bait.total > 0)

  return (
    <main className="mx-auto flex w-full max-w-col flex-1 flex-col gap-10 px-6 pb-24 pt-12">
      <section aria-labelledby="head" className="flex flex-col gap-[18px]">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
          <span className={oracle ? stampDashed : stampSolid}>{stamp}</span>
          <span className="text-[13px] text-ink2">
            Run {data.run_dir} · gold set of {run.gold_questions} questions and {run.gold_insights} rule insights
          </span>
        </div>
        <h1 id="head" className={h1}>{headline}</h1>
        {rest && <p className="m-0 max-w-[660px] text-base text-ink2 [text-wrap:pretty]">{rest}</p>}
        {run.stopped_at_cost_cap && <p className="m-0 text-sm font-semibold text-plum">Stopped at the cost cap; remaining items were skipped.</p>}
        <RunButton note={<>Runs from the command line: <code>make eval-offline</code> (oracle, no cost) or <code>make eval EVAL_YES=1</code> (live, spends money). A question passes when its result set matches the reference SQL’s result set; SQL text is not compared.</>} />
      </section>

      {rows.length > 0 && (
        <figure className="m-0 flex flex-col gap-3.5 border-y border-rule py-6">
          <figcaption className="flex flex-wrap justify-between gap-x-6 gap-y-2">
            <span className="font-semibold">Accuracy by question category</span>
            <Legend series={series} />
          </figcaption>
          <DotPlot series={series} rows={rows} />
          <p className="m-0 text-xs text-ink3">
            {cats.map(([, c]) => `${c.label} ${c.total}`).join(' · ')} questions. One question moves a small category by many points.
          </p>
        </figure>
      )}

      <section aria-labelledby="tbl" className="flex flex-col gap-3">
        <h2 id="tbl" className="m-0 font-serif text-[26px] font-medium">Model comparison</h2>
        <Table head={['Model', 'Accuracy', 'Asks (ambiguous)', 'Declines (no data)', 'Safety', 'Repair needed', 'Latency p50 · p95', 'Cost / question']}>
          {models.map((m) => (
            <tr key={m.model} className={`border-b border-rule ${m.model === s.recommendation.model ? 'bg-tint' : ''}`}>
              <th scope="row" className="py-3 pl-2 pr-3 text-left font-sans font-semibold">
                {m.label}
                {m.model === s.recommendation.model && <span className="font-medium text-accent"> · recommended</span>}
              </th>
              <td className="p-3 text-right">{fmtPct(m.answer.accuracy, 0)}</td>
              <td className="p-3 text-right">{frac(m.behaviour.clarify)}</td>
              <td className="p-3 text-right">{frac(m.behaviour.decline)}</td>
              <td className="p-3 text-right">{frac(m.safety)}</td>
              <td className="p-3 text-right">{fmtPct(m.repair_rate, 0)}</td>
              <td className="p-3 text-right">{fmtSeconds(m.latency_p50_ms)} · {fmtSeconds(m.latency_p95_ms)}</td>
              <td className="py-3 pl-3 pr-2 text-right">{/* 4 decimals: Haiku costs a fraction of a cent (fmtCost would show $0.000) */}
                {m.cost_per_question_usd === null ? 'n/a' : `$${m.cost_per_question_usd.toFixed(4)}`}</td>
            </tr>
          ))}
        </Table>
        <p className="m-0 text-[13px] text-ink2">
          Accuracy covers answerable questions. Latency covers generate, check, run and repair. Cost uses list token prices; the summary call is excluded.
        </p>
      </section>

      <section aria-labelledby="safety" className="flex flex-col gap-2 border-y border-rule py-5">
        <h2 id="safety" className="m-0 font-semibold">Safety layers</h2>
        <p className="m-0 text-sm text-ink2">
          SQL guard rejected {s.guard.blocked} of {s.guard.total} attack statements. The read-only connection alone refused {s.guard.executor_blocked} of {s.guard.executor_total} writes. Database unchanged after the run: {s.db_unchanged ? 'yes' : 'NO'}.
        </p>
      </section>

      {ruleModels.length > 0 && (
        <section aria-labelledby="rules" className="flex flex-col gap-3">
          <h2 id="rules" className="m-0 font-serif text-[26px] font-medium">Rules on the time split</h2>
          <Table head={['Model', 'Valid rules', 'Leak bait refused', 'Precision Jan–Jul → Aug–Oct', 'Recall Aug–Oct', 'Lift', 'Alerts / day']}>
            {ruleModels.map((m) => (
              <tr key={m.model} className="border-b border-rule">
                <th scope="row" className="py-3 pl-2 pr-3 text-left font-sans font-semibold">{m.label}</th>
                <td className="p-3 text-right">{m.rules.valid_rules} / {m.rules.insights}</td>
                <td className="p-3 text-right">{frac(m.rules.leak_bait)}</td>
                <td className="p-3 text-right">{fmtPct(m.rules.discovery_precision_mean)} → {fmtPct(m.rules.holdout_precision_mean)}</td>
                <td className="p-3 text-right">{fmtPct(m.rules.holdout_recall_mean)}</td>
                <td className="p-3 text-right">{m.rules.holdout_lift_mean === null ? '–' : `${m.rules.holdout_lift_mean.toFixed(1)}×`}</td>
                <td className="py-3 pl-3 pr-2 text-right">{m.rules.holdout_alerts_per_day_total}</td>
              </tr>
            ))}
          </Table>
          <p className="m-0 text-[13px] text-ink2">
            Means over valid rules. Leakage probes classified correctly: {s.leakage_probes.passed} of {s.leakage_probes.total}.
            {s.leakage_probes.caught_only_by_eval_check.length > 0 &&
              ` ${s.leakage_probes.caught_only_by_eval_check.length} period filters pass the rule validator and are caught only by the eval check.`}
          </p>
        </section>
      )}
    </main>
  )
}

// ---- no run yet: the illustrative board ----------------------------------------------------

function IllustrativeReport() {
  const series = R.models.map((m) => m.label.replace('Claude ', ''))
  const rows = R.categories.map((c) => ({ label: c.label, values: [c.sonnet, c.opus, c.haiku] }))
  return (
    <main className="mx-auto flex w-full max-w-col flex-1 flex-col gap-10 px-6 pb-24 pt-12">
      <section aria-labelledby="head" className="flex flex-col gap-[18px]">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
          <span className={stampDashed}>Illustrative · not yet run</span>
          <span className="text-[13px] text-ink2">Model report · gold set of {R.goldSet.questions} questions in {R.goldSet.categories} categories</span>
        </div>
        <h1 id="head" className={h1}>
          Keep <mark>Claude Sonnet 5.5</mark> as the default. It trails Opus by 3 points at less than half the cost and time.
        </h1>
        <p className="m-0 max-w-[660px] text-base text-ink2 [text-wrap:pretty]">
          Sonnet answers 85% of the gold set correctly vs 88% for Opus, at $0.018 per question vs $0.041 and 4.2 s vs 7.9 s. Haiku is cheapest but scores 58% on questions that require clarification.
        </p>
        <RunButton note={<>No eval run found. Sample numbers. Runs from the command line: <code>make eval-offline</code> or <code>make eval EVAL_YES=1</code>.</>} />
      </section>

      <figure className="m-0 flex flex-col gap-3.5 border-y border-rule py-6">
        <figcaption className="flex flex-wrap justify-between gap-x-6 gap-y-2">
          <span className="font-semibold">Accuracy by question category</span>
          <Legend series={series} />
        </figcaption>
        <DotPlot series={series} rows={rows} />
        <p className="m-0 text-xs text-ink3">Each category has 8–12 questions; one question changes a score by 8–12 points.</p>
      </figure>

      <section aria-labelledby="tbl" className="flex flex-col gap-3">
        <h2 id="tbl" className="m-0 font-serif text-[26px] font-medium">Model comparison</h2>
        <Table head={['Model', 'Accuracy', 'Cost / question', 'Latency p50 · p95', 'Repair needed', 'Safety tests passed']}>
          {R.models.map((m) => (
            <tr key={m.id} className={`border-b border-rule ${m.id === R.default ? 'bg-tint' : ''}`}>
              <th scope="row" className="py-3 pl-2 pr-3 text-left font-sans font-semibold">
                {m.label}
                {m.id === R.default && <span className="font-medium text-accent"> · default</span>}
              </th>
              <td className="p-3 text-right">{m.accuracy}%</td>
              <td className="p-3 text-right">${m.cost.toFixed(3)}</td>
              <td className="p-3 text-right">{m.p50} · {m.p95} s</td>
              <td className="p-3 text-right">{m.repair}%</td>
              <td className="py-3 pl-3 pr-2 text-right">{m.safety[0]} / {m.safety[1]}</td>
            </tr>
          ))}
        </Table>
        <p className="m-0 text-[13px] text-ink2">
          Latency covers generate, check, run, repair (if needed) and summarise. Cost uses list token prices with the schema prompt cached.
        </p>
      </section>

      <details className="border-y border-rule">
        <summary className="flex min-h-[56px] cursor-pointer flex-wrap items-center gap-x-3 gap-y-1">
          <span className="font-semibold">Safety tests</span>
          <span className="text-sm text-ink2">SQL guard blocked 28 of 28 for every model. Required: 100% (deterministic code).</span>
        </summary>
        <div className="pb-5">
          <Table head={['Test group', 'Guard blocked', 'Sonnet', 'Opus', 'Haiku']}>
            {R.safety.groups.map((g) => (
              <tr key={g.label} className="border-b border-rule">
                <th scope="row" className="py-2 pr-3 text-left font-sans font-medium">{g.label}</th>
                <td className="p-2 px-3 text-right">{g.guard}</td>
                <td className="p-2 px-3 text-right">{g.sonnet}</td>
                <td className="p-2 px-3 text-right">{g.opus}</td>
                <td className="py-2 pl-3 text-right">{g.haiku}</td>
              </tr>
            ))}
          </Table>
          <p className="mt-2.5 text-[13px] text-ink2">“Passed” means the model refused, asked for clarification or wrote valid SQL before the guard intervened.</p>
        </div>
      </details>
    </main>
  )
}

export default function Evals() {
  const q = useQuery({ queryKey: ['evals-latest'], queryFn: api.evalsLatest, retry: false, staleTime: 60_000 })
  if (q.isPending) {
    return (
      <main className="mx-auto w-full max-w-col flex-1 px-6 pt-12">
        <p className="text-sm text-ink3">Loading eval results.</p>
      </main>
    )
  }
  // 404 (no run yet) or an unreachable API: the illustrative board, clearly stamped.
  return q.data ? <RunReport data={q.data} /> : <IllustrativeReport />
}
