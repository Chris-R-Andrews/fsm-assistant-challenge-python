import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { api, errorReason } from '../api/client'
import type { Cell, ProposeOut, RuleEvaluation, WindowScore } from '../api/types'
import { DataTable } from '../components/DataTable'
import { SlopeChart } from '../components/SlopeChart'
import {
  ArrowLeft,
  btnGhost,
  btnPrimary,
  btnSmall,
  CheckIcon,
  CrossIcon,
  Dot,
  EditIcon,
  Eyebrow,
  linkBtn,
  SpinIcon,
  Tabs,
} from '../components/ui'
import { fmtInt, fmtLift, fmtPct, fmtPerDay, fmtSeconds, windowLabel, windowLabelYear } from '../lib/format'
import { useRuleBook, type RuleStatus, type SavedRule } from '../lib/rulebook'
import { useModelLabel, useSession } from '../lib/session'
import { highlightSql } from '../lib/sql'
import { judge, windowOf } from '../lib/verdict'
import { useWindows } from '../lib/windows'

interface RuleState {
  insight: string
  where: string
  rationale: string
  assumptions: string[]
  model: string | null
  evaluation: RuleEvaluation | null
  fromQuestion?: string
  fromNumber?: number
  investigationId?: string
  investigationTitle?: string
}

interface Handoff {
  insight?: string
  contextSql?: string | null
  fromQuestion?: string
  fromNumber?: number
  investigationId?: string
  investigationTitle?: string
}

export default function Rules() {
  const location = useLocation()
  const handoff = (location.state ?? {}) as Handoff
  const { model, openInvestigation, investigations } = useSession()
  const navigate = useNavigate()
  const book = useRuleBook()

  const [rule, setRule] = useState<RuleState | null>(null)
  const [insightDraft, setInsightDraft] = useState('')
  const [clarifyReply, setClarifyReply] = useState('')
  const [proposed, setProposed] = useState<ProposeOut | null>(null)
  const [editing, setEditing] = useState(false)
  const [draftWhere, setDraftWhere] = useState('')
  const [tab, setTab] = useState<'score' | 'match'>('score')
  const contextSql = handoff.contextSql ?? null
  const queryClient = useQueryClient()

  const evaluate = useMutation({
    mutationFn: (where: string) => api.evaluateRule(where),
    onSuccess: (ev, where) => {
      setRule((r) => ({ ...(r ?? blank(where)), where, evaluation: ev }))
      // A failed proposal no longer applies once a clause has been scored.
      propose.reset()
      setProposed((p) => (p && p.status !== 'ok' ? null : p))
      setEditing(false)
    },
  })
  const propose = useMutation({
    mutationFn: (insight: string) => api.proposeRule({ insight, model, context_sql: contextSql }),
    onSuccess: (p, insight) => {
      void queryClient.invalidateQueries({ queryKey: ['spend'] }) // the header's all-time spend
      setProposed(p)
      if (p.status === 'ok' && p.where_clause) {
        setRule({
          insight,
          where: p.where_clause,
          rationale: p.rationale,
          assumptions: p.assumptions,
          model: p.model,
          evaluation: p.evaluation,
          fromQuestion: handoff.fromQuestion,
          fromNumber: handoff.fromNumber,
          investigationId: handoff.investigationId,
          investigationTitle: handoff.investigationTitle,
        })
        setEditing(false)
      }
    },
  })

  // A hand-off from Explore proposes once per navigation.
  const started = useRef<string | null>(null)
  useEffect(() => {
    if (handoff.insight && started.current !== location.key) {
      started.current = location.key
      setInsightDraft(handoff.insight)
      propose.mutate(handoff.insight)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [location.key])

  const win = useWindows()
  const modelLabel = useModelLabel(rule?.model)
  const ev = rule?.evaluation ?? null
  const verdict = ev ? judge(ev) : null

  const save = (status: RuleStatus) => {
    if (!rule) return
    const h = ev && windowOf(ev.windows, 'holdout')
    book.save({
      name: rule.insight.length > 80 ? `${rule.insight.slice(0, 77)}…` : rule.insight,
      where: rule.where,
      status,
      precision: h?.precision ?? null,
      recall: h?.recall ?? null,
      alerts: h?.alerts ?? null,
      note: status === 'Rejected' ? 'rejected' : h ? `${fmtInt(h.alerts)} alerts` : '',
      investigationId: rule.investigationId,
      investigationTitle: rule.investigationTitle,
    })
  }

  const open = (r: SavedRule) => {
    setRule({ ...blank(r.where), insight: r.name, investigationId: r.investigationId, investigationTitle: r.investigationTitle })
    setProposed(null)
    evaluate.mutate(r.where)
    window.scrollTo?.({ top: 0 })
  }

  const err = (m: { error: unknown }) =>
    m.error ? (
      <p role="alert" className="m-0 text-sm font-semibold text-plum">
        {errorReason(m.error)}
      </p>
    ) : null

  return (
    <main className="mx-auto flex w-full max-w-col flex-1 flex-col gap-10 px-6 pb-24 pt-10">
      <nav aria-label="Where this rule came from" className="flex flex-wrap justify-between gap-x-6 gap-y-2 text-sm">
        <Link
          to="/"
          onClick={() => rule?.investigationId && openInvestigation(rule.investigationId)}
          className="inline-flex min-h-[44px] items-center gap-1.5 font-medium">
          <ArrowLeft />
          {rule?.fromNumber
            ? `From entry ${String(rule.fromNumber).padStart(2, '0')}: ${rule.fromQuestion ?? ''}`
            : 'Back to Explore'}
        </Link>
        <a href="#rulebook" className="inline-flex min-h-[44px] items-center font-medium">
          Rule book · {book.rules.length}
        </a>
      </nav>

      {/* Drafting form: shown until a rule exists, and available to start another. */}
      {!rule && !propose.isPending && (
        <section aria-labelledby="draft" className="flex flex-col gap-4">
          <h1 id="draft" className="m-0 font-serif text-[36px] font-medium leading-[1.25] tracking-[-0.015em]">
            Create a rule from a pattern
          </h1>
          <p className="m-0 max-w-[620px] text-ink2">
            Describe the pattern, or select “Create rule from finding” under an answer in Explore. A WHERE
            clause on transactions is proposed and scored on the discovery ({win.discovery}) and holdout
            ({win.holdout}) windows.
          </p>
          <form
            className="flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault()
              if (insightDraft.trim()) propose.mutate(insightDraft.trim())
            }}
          >
            <label htmlFor="insight" className="text-[13px] text-ink2">Insight</label>
            <textarea
              id="insight"
              rows={3}
              value={insightDraft}
              onChange={(e) => setInsightDraft(e.target.value)}
              className="rounded border border-rule3 bg-white px-4 py-3 font-serif text-[19px] leading-[1.4]"
              placeholder="Example: large online transactions late at night"
            />
            <div className="flex flex-wrap gap-3">
              <button type="submit" className={btnPrimary} disabled={!insightDraft.trim()}>Propose rule</button>
              <button
                type="button"
                className={btnGhost}
                onClick={() => {
                  propose.reset()
                  setProposed(null)
                  setRule(blank(''))
                  setDraftWhere('')
                  setEditing(true)
                }}
              >
                Write WHERE clause manually
              </button>
            </div>
          </form>
        </section>
      )}

      {propose.isPending && (
        <p role="status" className="m-0 flex flex-wrap items-center gap-x-2 text-sm font-semibold">
          <SpinIcon />
          Proposing rule
          <span className="font-normal text-ink2">→ safety check → scoring on discovery ({win.discoveryShort}) and holdout ({win.holdoutShort})</span>
        </p>
      )}
      {err(propose)}

      {proposed && proposed.status !== 'ok' && !propose.isPending && (
        <section className="flex flex-col gap-3">
          <p className="m-0 font-serif text-[26px] leading-[1.35]">
            {proposed.status === 'needs_clarification'
              ? (proposed.clarifying_question ?? 'Clarification needed.')
              : (proposed.error ?? 'No rule produced.')}
          </p>
          {proposed.status === 'needs_clarification' && (
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault()
                if (clarifyReply.trim()) {
                  propose.mutate(`${proposed.insight} (${clarifyReply.trim()})`)
                  setClarifyReply('')
                }
              }}
            >
              <label htmlFor="clarify" className="sr-only">Answer</label>
              <input id="clarify" value={clarifyReply} onChange={(e) => setClarifyReply(e.target.value)} className="min-h-[44px] min-w-0 flex-1 rounded border border-rule3 bg-white px-3" />
              <button type="submit" className={btnPrimary} disabled={!clarifyReply.trim()}>Submit answer</button>
            </form>
          )}
          {proposed.status === 'failed' && proposed.attempts.length > 0 && (
            <ul className="m-0 list-none p-0 text-[13px] text-ink2">
              {proposed.attempts.map((a, i) => (
                <li key={i}><code className="font-mono">{a.where_clause}</code> {a.error && <span className="text-plum">· {a.error}</span>}</li>
              ))}
            </ul>
          )}
        </section>
      )}

      {rule && (
        <>
          <section aria-labelledby="rule" className="flex flex-col gap-[18px]">
            <Eyebrow>
              DRAFT RULE{rule.model ? ` · PROPOSED BY ${modelLabel.toUpperCase()}` : ' · WRITTEN MANUALLY'}
              {proposed?.replayed && (proposed.hand_authored ? ' · HAND-AUTHORED DEMO RESPONSE' : ' · RECORDED RESPONSE')}
            </Eyebrow>
            <h1 id="rule" className="m-0 font-serif text-[36px] font-medium leading-[1.25] tracking-[-0.015em] [text-wrap:pretty] max-sm:text-[28px]">
              {rule.insight || 'Manual rule'}
            </h1>
            <div className="flex flex-col gap-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-[13px] text-ink2">WHERE clause on <code className="font-mono">transactions</code></span>
                {!editing && (
                  <button
                    type="button"
                    className={btnSmall}
                    onClick={() => {
                      setDraftWhere(rule.where)
                      setEditing(true)
                    }}
                  >
                    <EditIcon />
                    Edit
                  </button>
                )}
              </div>
              {!editing ? (
                <pre className="m-0 overflow-x-auto rounded bg-well px-5 py-4 font-mono text-sm leading-[1.65]">
                  <code>{highlightSql(rule.where)}</code>
                </pre>
              ) : (
                <>
                  <label htmlFor="where" className="sr-only">WHERE clause</label>
                  <textarea
                    id="where"
                    rows={3}
                    value={draftWhere}
                    onChange={(e) => setDraftWhere(e.target.value)}
                    spellCheck={false}
                    className="resize-y rounded border border-accent bg-white px-5 py-4 font-mono text-sm leading-[1.65]"
                  />
                  <p className="m-0 text-[13px] text-ink2">
                    Subqueries may read cards, users, merchants, merchant_locations and mcc_codes.
                    fraud_labels is not allowed: a rule must work before a label exists.
                  </p>
                  {err(evaluate)}
                  <div className="flex gap-2">
                    <button
                      type="button"
                      className={btnPrimary}
                      disabled={evaluate.isPending || !draftWhere.trim()}
                      onClick={() => evaluate.mutate(draftWhere.trim())}
                    >
                      {evaluate.isPending ? 'Scoring…' : 'Score this clause'}
                    </button>
                    <button type="button" className={btnGhost} onClick={() => { setEditing(false); evaluate.reset() }}>Cancel</button>
                  </div>
                </>
              )}
            </div>
            {rule.rationale && <Rationale rationale={rule.rationale} assumptions={rule.assumptions} />}
          </section>

          {evaluate.isPending && !editing && (
            <p role="status" className="m-0 flex items-center gap-2 text-sm font-semibold"><SpinIcon />Scoring on both windows…</p>
          )}
          {!editing && err(evaluate)}

          {ev && verdict && (
            <section aria-labelledby="verdict" className="flex flex-col gap-6">
              <div className="flex flex-col gap-2">
                <span
                  className={`inline-flex items-center gap-1.5 self-start rounded-sm px-2.5 py-1 text-xs font-semibold uppercase tracking-[0.06em] text-white ${verdict.holds ? 'bg-accent' : 'bg-plum'}`}
                >
                  {verdict.holds ? <CheckIcon size={14} /> : <CrossIcon size={14} />}
                  {verdict.label}
                </span>
                <h2 id="verdict" className="m-0 font-serif text-[34px] font-normal leading-[1.25] tracking-[-0.01em] [text-wrap:pretty] max-sm:text-[26px]">
                  <HeadlineWithMark text={verdict.headline} mark={verdict.key} />
                </h2>
                <p className="m-0 text-[13px] text-ink3">{verdict.reasons.join(' ')}</p>
                {ev.warnings.map((w) => <p key={w} className="m-0 text-[13px] text-plum">{w}</p>)}
              </div>

              <div className="flex flex-wrap items-stretch gap-8 border-y border-rule py-6">
                <figure className="m-0 flex min-w-0 flex-[1_1_400px] flex-col gap-2">
                  <figcaption className="text-[13px] font-semibold">Discovery vs holdout</figcaption>
                  <SlopeChart discovery={verdict.discovery} holdout={verdict.holdout} />
                </figure>
                <dl className="m-0 flex flex-[1_1_220px] flex-col justify-center gap-[18px]">
                  <Figure label="Lift over base rate" big={fmtLift(verdict.holdout.lift)} small={`discovery ${fmtLift(verdict.discovery.lift)}`} />
                  <Figure
                    label="Alerts to review"
                    big={`${fmtPerDay(verdict.holdout.alerts_per_day)} a day`}
                    small={`${fmtInt(verdict.holdout.alerts)} in ${windowLabel(verdict.holdout)}`}
                  />
                  <Figure label="Fraud caught" big={fmtInt(verdict.holdout.fraud_caught)} small={`of ${fmtInt(verdict.holdout.fraud)} cases`} />
                </dl>
              </div>

              <div className="flex flex-wrap items-center gap-3">
                <button type="button" className={btnPrimary} onClick={() => save('Candidate')}>Save as candidate</button>
                <button type="button" className={btnGhost} onClick={() => save('Draft')}>Save as draft</button>
                {!verdict.holds && <button type="button" className={btnGhost} onClick={() => save('Rejected')}>Reject rule</button>}
                <button type="button" className={btnGhost} onClick={() => { setRule(null); setProposed(null); evaluate.reset() }}>Propose new rule</button>
                <span className="ml-auto text-[13px] text-ink3">
                  Scored in {fmtSeconds(ev.query_ms)} on {fmtInt(verdict.discovery.transactions + verdict.holdout.transactions)} transactions
                </span>
              </div>
            </section>
          )}

          {ev && (
            <section aria-label="Detail" className="flex flex-col gap-4">
              <Tabs label="Detail" value={tab} onChange={setTab} tabs={[['score', 'Scorecard'], ['match', 'Matched transactions']]} />
              {tab === 'score' ? <Scorecard windows={ev.windows} /> : <Matches ev={ev} />}
            </section>
          )}
        </>
      )}

      <RuleBook
        rules={book.rules}
        onOpen={open}
        onRemove={book.remove}
        titleOf={(r) => investigations.find((i) => i.id === r.investigationId)?.title || r.investigationTitle || ''}
        isSaved={(id) => investigations.some((i) => i.id === id)}
        onOpenInvestigation={(id) => {
          openInvestigation(id)
          navigate('/')
        }}
      />
    </main>
  )
}

function blank(where: string): RuleState {
  return { insight: '', where, rationale: '', assumptions: [], model: null, evaluation: null }
}

function HeadlineWithMark({ text, mark }: { text: string; mark: string }) {
  const i = text.indexOf(mark)
  if (i < 0) return <>{text}</>
  return (
    <>
      {text.slice(0, i)}
      <mark>{mark}</mark>
      {text.slice(i + mark.length)}
    </>
  )
}

function Figure({ label, big, small }: { label: string; big: string; small: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-[13px] text-ink2">{label}</dt>
      <dd className="m-0 font-serif text-[40px] font-medium leading-[1.1]">
        {big}
        <span className="ml-2 font-sans text-[13px] font-normal text-ink2">{small}</span>
      </dd>
    </div>
  )
}

function Rationale({ rationale, assumptions }: { rationale: string; assumptions: string[] }) {
  const sentences = rationale.match(/[^.!?]+[.!?]*/g)?.map((s) => s.trim()).filter(Boolean) ?? [rationale]
  return (
    <details className="border-y border-rule">
      <summary className="flex min-h-[52px] cursor-pointer flex-wrap items-center gap-x-3 gap-y-1">
        <span className="font-semibold">Rationale</span>
        <span className="font-serif text-[17px] italic text-ink2">“{sentences[0]}”</span>
      </summary>
      <ul className="m-0 flex flex-col gap-2 pb-5 pl-5 pr-0 text-[#2E3833]">
        {sentences.slice(1).map((s, i) => <li key={i}>{s}</li>)}
        {assumptions.map((a, i) => <li key={`a${i}`}>Assumption: {a}</li>)}
        <li className="-ml-5 list-none text-[13px] text-ink3">All figures are computed by the scorer, not taken from model text.</li>
      </ul>
    </details>
  )
}

function Scorecard({ windows }: { windows: WindowScore[] }) {
  const d = windowOf(windows, 'discovery')
  const h = windowOf(windows, 'holdout')
  if (!d || !h) return null
  const rows: [string, string, (w: WindowScore) => string][] = [
    ['Precision', 'Fraud ÷ labelled matches', (w) => `${fmtPct(w.precision)}  ${fmtInt(w.fraud_caught)} / ${fmtInt(w.labelled_alerts)}`],
    ['Recall', 'Share of window fraud caught', (w) => `${fmtPct(w.recall)}  ${fmtInt(w.fraud_caught)} / ${fmtInt(w.fraud)}`],
    ['Lift', 'Precision ÷ base rate', (w) => `${fmtLift(w.lift)}  base ${fmtPct(w.base_rate, 3)}`],
    ['Alerts', 'All matches, labelled and unlabelled', (w) => fmtInt(w.alerts)],
    ['Alerts per day', 'Alerts ÷ days in the window', (w) => w.alerts_per_day.toFixed(1)],
    ['Fraud caught', 'Labelled fraud matched', (w) => `${fmtInt(w.fraud_caught)} of ${fmtInt(w.fraud)}`],
    ['Unlabelled matches', 'Status unknown, not legitimate', (w) => `${fmtInt(w.unlabelled_alerts)}  ${w.alerts ? Math.round((100 * w.unlabelled_alerts) / w.alerts) : 0}%`],
  ]
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b border-ink">
            <th scope="col" className="py-2.5 pr-3 text-left font-semibold">Measure</th>
            <th scope="col" className="px-3 py-2.5 text-right font-medium text-ink2">Discovery · {windowLabel(d)}</th>
            <th scope="col" className="py-2.5 pl-3 text-right font-semibold">Holdout · {windowLabel(h)}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([m, note, f]) => (
            <tr key={m} className="border-b border-rule">
              <th scope="row" className="py-2.5 pr-3 text-left font-medium">
                <span className="flex flex-col"><span>{m}</span><span className="text-xs font-normal text-ink3">{note}</span></span>
              </th>
              <td className="whitespace-pre px-3 py-2.5 text-right font-mono text-[13px] text-ink2">{f(d)}</td>
              <td className="whitespace-pre py-2.5 pl-3 text-right font-mono text-[13px] font-medium">{f(h)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2.5 text-[13px] text-ink2">
        Precision and recall use labelled transactions only. Unlabelled matches have unknown status and
        still count as alerts.
      </p>
    </div>
  )
}

function Matches({ ev }: { ev: RuleEvaluation }) {
  const holdout = windowOf(ev.windows, 'holdout')
  const li = ev.sample_columns.indexOf('is_fraud')
  const label = (v: Cell) =>
    v === 1 ? (
      <span className="whitespace-nowrap bg-hl px-1.5 font-sans font-semibold text-ink">Fraud</span>
    ) : v === 0 ? (
      <span className="font-sans text-ink2">Not fraud</span>
    ) : (
      <span className="font-sans italic text-ink3">Unlabelled</span>
    )
  return (
    <DataTable
      columns={ev.sample_columns}
      rows={ev.sample_rows}
      caption={`Sample of flagged holdout transactions${holdout ? `, ${windowLabelYear(holdout)}` : ''} · ${ev.sample_rows.length} shown`}
      renderCell={(v, c) => (li >= 0 && c === 'is_fraud' ? label(v) : undefined)}
    />
  )
}

const STATUS_STYLE: Record<RuleStatus, { text: string; dot: ReactNode }> = {
  Draft: { text: 'text-ink', dot: <Dot ring="#17201C" /> },
  Candidate: { text: 'text-accent', dot: <Dot fill="#0A6652" /> },
  Rejected: { text: 'text-ink3', dot: <Dot fill="#87918A" /> },
}

function RuleBook({
  rules,
  onOpen,
  onRemove,
  titleOf,
  isSaved,
  onOpenInvestigation,
}: {
  rules: SavedRule[]
  onOpen: (r: SavedRule) => void
  onRemove: (id: string) => void
  titleOf: (r: SavedRule) => string
  isSaved: (investigationId: string) => boolean
  onOpenInvestigation: (id: string) => void
}) {
  return (
    <section id="rulebook" aria-labelledby="book" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="book" className="m-0 font-serif text-[28px] font-medium">Rule book</h2>
        <span className="text-[13px] text-ink2">Holdout precision · recall (%) · stored in this browser</span>
      </div>
      {rules.length === 0 ? (
        <p className="m-0 border-t border-ink pt-3 text-sm text-ink2">
          No saved rules. Score a rule and save it as draft or candidate. Rules are stored in this browser
          until the API has a save endpoint.
        </p>
      ) : (
        <ul className="m-0 list-none border-t border-ink p-0">
          {rules.map((r) => {
            const st = STATUS_STYLE[r.status]
            return (
              <li key={r.id} className="flex flex-wrap items-center gap-x-2 border-b border-rule">
                <button
                  type="button"
                  onClick={() => onOpen(r)}
                  className="grid min-h-16 min-w-0 flex-1 grid-cols-[minmax(0,1fr)_128px_112px] items-center gap-4 border-0 bg-transparent py-3 text-left max-sm:grid-cols-[minmax(0,1fr)_96px]"
                >
                  <span className="flex min-w-0 flex-col">
                    <span className="font-semibold">{r.name}</span>
                    <span className="overflow-hidden text-ellipsis whitespace-nowrap font-mono text-xs text-ink2">{r.where}</span>
                  </span>
                  <span className="flex flex-col text-right">
                    <span className="font-mono text-sm font-medium">
                      {r.precision == null ? 'n/a' : (r.precision * 100).toFixed(1)} · {r.recall == null ? 'n/a' : (r.recall * 100).toFixed(1)}
                    </span>
                    <span className="text-xs text-ink3">{r.note}</span>
                  </span>
                  <span className={`inline-flex items-center gap-1.5 justify-self-end text-[13px] font-semibold max-sm:hidden ${st.text}`}>
                    {st.dot}
                    {r.status}
                  </span>
                </button>
                <button type="button" aria-label={`Remove ${r.name}`} onClick={() => onRemove(r.id)} className="min-h-[36px] border-0 bg-transparent px-2 text-ink3 hover:text-plum">
                  <CrossIcon size={14} />
                </button>
                {r.investigationId && !isSaved(r.investigationId) && (
                  <span className="basis-full pb-2.5 text-[13px] text-ink3">{`From "${titleOf(r)}" (no longer saved)`}</span>
                )}
                {r.investigationId && isSaved(r.investigationId) && (
                  <button
                    type="button"
                    onClick={() => onOpenInvestigation(r.investigationId!)}
                    className={`${linkBtn} basis-full pb-2.5 text-[13px]`}
                  >
                    {`From "${titleOf(r)}" →`}
                  </button>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
