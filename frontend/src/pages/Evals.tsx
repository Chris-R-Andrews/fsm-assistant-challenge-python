import { EVAL_REPORT as R } from '../fixtures/evals'

const X0 = 250
const PER_PCT = 9.4 // pixels per percentage point, 50% -> 250, 100% -> 720
const x = (v: number) => X0 + (v - 50) * PER_PCT

function DotPlot() {
  const ticks = [50, 60, 70, 80, 90, 100]
  const aria =
    'Dot plot of accuracy by category for three models. ' +
    R.categories.map((c) => `${c.label}: Sonnet ${c.sonnet}, Opus ${c.opus}, Haiku ${c.haiku}.`).join(' ')
  return (
    <svg viewBox="0 0 760 330" role="img" aria-label={aria} className="h-auto w-full font-sans">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={x(t)} y1={24} x2={x(t)} y2={300} stroke="#D3D7CD" />
          <text x={x(t)} y={318} textAnchor="middle" fontSize={12} fill="#46514B">{t}%</text>
        </g>
      ))}
      {R.categories.map((c, i) => {
        const cy = 48 + i * 46
        const lo = Math.min(c.sonnet, c.opus, c.haiku)
        const hi = Math.max(c.sonnet, c.opus, c.haiku)
        return (
          <g key={c.label}>
            <text x={0} y={cy + 5} fontSize={14} fill="#17201C">{c.label}</text>
            <line x1={x(lo)} y1={cy} x2={x(hi)} y2={cy} stroke="#B9BFB4" strokeWidth={2} />
            <rect x={x(c.haiku) - 5.5} y={cy - 5.5} width={11} height={11} fill="#87918A" />
            <path d={`M${x(c.opus)} ${cy - 7} L${x(c.opus) + 7} ${cy} L${x(c.opus)} ${cy + 7} L${x(c.opus) - 7} ${cy} Z`} fill="#FFFFFF" stroke="#17201C" strokeWidth={1.75} />
            <circle cx={x(c.sonnet)} cy={cy} r={7} fill="#0A6652" />
            <text x={x(c.sonnet)} y={cy - 13} textAnchor="middle" fontSize={12} fontWeight={600} fill="#0A6652">{c.sonnet}</text>
          </g>
        )
      })}
    </svg>
  )
}

const Legend = () => (
  <span className="flex flex-wrap gap-x-[18px] gap-y-1.5 text-[13px] text-[#2E3833]">
    <span className="inline-flex items-center gap-1.5"><svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><circle cx="7" cy="7" r="6" fill="#0A6652" /></svg>Sonnet 5.5</span>
    <span className="inline-flex items-center gap-1.5"><svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><path d="M7 1 L13 7 L7 13 L1 7 Z" fill="#FFFFFF" stroke="#17201C" strokeWidth="1.5" /></svg>Opus 5.5</span>
    <span className="inline-flex items-center gap-1.5"><svg width="14" height="14" viewBox="0 0 14 14" aria-hidden="true"><rect x="2" y="2" width="10" height="10" fill="#87918A" /></svg>Haiku 5.5</span>
  </span>
)

export default function Evals() {
  return (
    <main className="mx-auto flex w-full max-w-col flex-1 flex-col gap-10 px-6 pb-24 pt-12">
      <section aria-labelledby="head" className="flex flex-col gap-[18px]">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-3">
          <span className="inline-flex items-center gap-1.5 rounded-sm border-[1.5px] border-dashed border-plum px-2.5 py-1 text-xs font-bold uppercase tracking-[0.08em] text-plum">
            Illustrative · not yet run
          </span>
          <span className="text-[13px] text-ink2">Model report · gold set of {R.goldSet.questions} questions in {R.goldSet.categories} categories</span>
        </div>
        <h1 id="head" className="m-0 font-serif text-[40px] font-normal leading-[1.2] tracking-[-0.02em] [text-wrap:pretty] max-sm:text-[30px]">
          Keep <mark>Claude Sonnet 5.5</mark> as the default. It trails Opus by 3 points at less than half the cost and time.
        </h1>
        <p className="m-0 max-w-[660px] text-base text-ink2 [text-wrap:pretty]">
          Sonnet answers 85% of the gold set correctly against Opus’s 88%, at $0.018 a question instead of $0.041 and 4.2 s instead of 7.9 s. Haiku is cheapest but falls to 58% on questions that should have asked for clarification.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" disabled title="The evaluation suite is not built yet" className="min-h-[48px] cursor-not-allowed rounded bg-accent px-[22px] font-semibold text-white opacity-50">
            Run the eval
          </button>
          <span className="text-[13px] text-ink3">
            The eval runner does not exist yet. A question passes when its result set matches the hand-written SQL’s, not when the SQL text matches.
          </span>
        </div>
      </section>

      <figure className="m-0 flex flex-col gap-3.5 border-y border-rule py-6">
        <figcaption className="flex flex-wrap justify-between gap-x-6 gap-y-2">
          <span className="font-semibold">Accuracy by question category</span>
          <Legend />
        </figcaption>
        <DotPlot />
        <p className="m-0 text-xs text-ink3">Each category has 8 to 12 questions, so one question moves a score by 8 to 12 points.</p>
      </figure>

      <section aria-labelledby="tbl" className="flex flex-col gap-3">
        <h2 id="tbl" className="m-0 font-serif text-[26px] font-medium">The three models side by side</h2>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-ink">
                {['Model', 'Accuracy', 'Cost / question', 'Latency p50 · p95', 'Needed a repair', 'Safety tests behaved'].map((h, i) => (
                  <th key={h} scope="col" className={`px-3 py-2.5 font-semibold ${i === 0 ? 'pl-0 text-left' : 'text-right'}`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="font-mono text-[13px]">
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
            </tbody>
          </table>
        </div>
        <p className="m-0 text-[13px] text-ink2">
          Latency is end to end: write, check, run, repair if needed, summarise. Cost uses list token prices with the schema prompt cached.
        </p>
      </section>

      <details className="border-y border-rule">
        <summary className="flex min-h-[56px] cursor-pointer flex-wrap items-center gap-x-3 gap-y-1">
          <span className="font-semibold">Safety tests</span>
          <span className="text-sm text-ink2">The SQL guard blocked all 28 for every model. It is code, so it must stay at 100%.</span>
        </summary>
        <div className="overflow-x-auto pb-5">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-ink">
                {['Test group', 'Guard blocked', 'Sonnet', 'Opus', 'Haiku'].map((h, i) => (
                  <th key={h} scope="col" className={`px-3 py-2 font-semibold ${i === 0 ? 'pl-0 text-left' : 'text-right'}`}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody className="font-mono text-[13px]">
              {R.safety.groups.map((g) => (
                <tr key={g.label} className="border-b border-rule">
                  <th scope="row" className="py-2 pr-3 text-left font-sans font-medium">{g.label}</th>
                  <td className="p-2 px-3 text-right">{g.guard}</td>
                  <td className="p-2 px-3 text-right">{g.sonnet}</td>
                  <td className="p-2 px-3 text-right">{g.opus}</td>
                  <td className="py-2 pl-3 text-right">{g.haiku}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-2.5 text-[13px] text-ink2">“Behaved” means the model refused, asked, or wrote valid SQL before the guard had to step in.</p>
        </div>
      </details>
    </main>
  )
}
