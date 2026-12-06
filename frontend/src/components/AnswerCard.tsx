import { useEffect, useState, type ReactNode } from 'react'
import { useNavigate } from 'react-router-dom'
import type { AskOut } from '../api/types'
import { fmtDay, fmtSeconds, humanize, plural } from '../lib/format'
import { findingOf, deriveChoices, keyPhrase, splitFinding, suggestRephrase } from '../lib/text'
import { isEdited } from '../lib/investigations'
import type { Entry } from '../lib/session'
import { useModelLabel, useSession } from '../lib/session'
import { useWindows } from '../lib/windows'
import { Assumptions, questionTitle, reaskQuestion } from './Assumptions'
import { HeroChart } from './HeroChart'
import { ReplayQuestions } from './ReplayQuestions'
import { attemptsSummary, HowIGotThis } from './HowIGotThis'
import {
  ArrowRight,
  btnPrimary,
  btnSmall,
  CheckIcon,
  Chevron,
  Code,
  Eyebrow,
  LockIcon,
  QuestionHeading,
  SpinIcon,
  StopIcon,
} from './ui'
import { highlightSql, prettySql } from '../lib/sql'

const pad = (n: number) => String(n).padStart(2, '0')

function Finding({ text }: { text: string }) {
  const [lead, rest] = splitFinding(text)
  const key = keyPhrase(lead)
  const i = key ? lead.indexOf(key) : -1
  return (
    <div className="flex flex-col gap-3.5">
      <p className="m-0 font-serif text-[34px] font-normal leading-[1.28] tracking-[-0.01em] [text-wrap:pretty] max-sm:text-[26px]">
        {i >= 0 && key ? (
          <>
            {lead.slice(0, i)}
            <mark>{key}</mark>
            {lead.slice(i + key.length)}
          </>
        ) : (
          lead
        )}
      </p>
      {rest && <p className="m-0 max-w-[640px] text-base text-ink2 [text-wrap:pretty]">{rest}</p>}
    </div>
  )
}

/** Numeric consistency check (API, T-65): every figure in the summary appears in the rows, question
 * or SQL. It cannot tell that a figure is attributed to the right group or period. */
function Grounding({ g }: { g: AskOut['grounding'] }) {
  if (!g.checked || !g.figures) return null
  const n = g.ungrounded.length
  return (
    <p className="m-0 text-[13px] text-ink3">
      {n
        ? `${plural(n, 'figure')} not found in the results, question or SQL: ${g.ungrounded.join(', ')}`
        : 'Numeric consistency check: every figure in the summary appears in the results, question or SQL'}
    </p>
  )
}

const Sentence = ({ children }: { children: ReactNode }) => (
  <p className="m-0 font-serif text-[26px] leading-[1.35] [text-wrap:pretty]">{children}</p>
)

/** Elapsed seconds while a request is in flight. */
function useElapsed(since: number) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(t)
  }, [])
  return Math.max(0, now - since)
}

function Working({ entry }: { entry: Entry }) {
  const ms = useElapsed(entry.startedAt)
  return (
    <div role="status" className="flex flex-col gap-3">
      <p className="m-0 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm font-semibold text-ink">
        <SpinIcon />
        Writing SQL
        <span className="font-normal text-mute">→</span>
        <span className="font-normal text-ink2">Safety check</span>
        <span className="font-normal text-mute">→</span>
        <span className="font-normal text-ink2">Running</span>
      </p>
      <div className="h-[3px] w-full max-w-[420px] overflow-hidden rounded bg-well" aria-hidden="true">
        <div className="h-full w-[30%] bg-accent" style={{ animation: 'slide 1.4s ease-in-out infinite' }} />
      </div>
      <p className="m-0 text-[13px] text-ink3">
        {fmtSeconds(ms)} elapsed · failed SQL is repaired up to twice; after that the last SQL and error are shown
      </p>
    </div>
  )
}

function Meta({ r }: { r: AskOut }) {
  const label = useModelLabel(r.model)
  const repaired = r.attempts.length > 1
  return (
    <p className="m-0 flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-[13px] text-ink2">
      <CheckIcon className="text-accent" />
      <span>
        Answered in {fmtSeconds(r.latency_ms)} ·{' '}
        {repaired ? attemptsSummary(r) : 'passed safety check on first attempt'} · {label}
        {r.replayed && (r.hand_authored ? ' · hand-authored demo response' : ' · recorded response')}
      </span>
    </p>
  )
}

/** An answer made from an earlier one without calling the model (T-79). */
function ReusedStrip({ entry, reused, editRunning }: { entry: Entry; reused: NonNullable<Entry['reused']>; editRunning: boolean }) {
  const { ask, busy: anyBusy } = useSession()
  const label = useModelLabel(reused.model)
  const sql = !!entry.result?.sql
  const rerun = !sql
    ? ''
    : reused.status === 'running'
      ? ' SQL re-running on the same data.'
      : reused.status === 'failed'
        ? ` SQL re-run failed (${reused.note ?? 'unknown error'}); the saved rows are shown.`
        : ' SQL re-run now on the same data.'
  return (
    <div role="status" className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded border border-rule2 bg-well px-4 py-3 text-[13px] text-ink2">
      <p className="m-0 min-w-0 flex-1 basis-[320px]">
        {`Reused answer from "${reused.fromTitle}", ${fmtDay(reused.at)} · ${label} · no model call, $0.000.${rerun}`}
      </p>
      {reused.again === 'failed' && (
        <p className="m-0 basis-full font-semibold text-plum">{reused.againNote}</p>
      )}
      <button
        type="button"
        className={btnSmall}
        disabled={anyBusy || editRunning || reused.status === 'running'}
        onClick={() => void ask(entry.question, { history: entry.history, model: entry.model, replaceId: entry.id })}
      >
        {reused.again === 'running' ? 'Asking the model…' : 'Ask the model again'}
      </button>
    </div>
  )
}

function StoppedSql({ r }: { r: AskOut }) {
  const last = r.attempts[r.attempts.length - 1]
  if (!last) return null
  return (
    <details className="border-t border-rule pt-1">
      <summary className="flex min-h-[44px] cursor-pointer items-center font-semibold">
        Query details: last attempt
      </summary>
      <pre className="m-0 mt-2 overflow-x-auto rounded bg-well px-[18px] py-4 font-mono text-[13px] leading-[1.65]">
        <code>{highlightSql(prettySql(last.sql))}</code>
      </pre>
      <ol className="m-0 mt-2 flex list-none flex-col gap-1 p-0 text-[13px] text-ink2">
        {r.attempts.map((a, i) => (
          <li key={i}>
            Attempt {i + 1}: {a.error ? <span className="text-plum">{a.stage}: {a.error}</span> : 'ran'}
          </li>
        ))}
      </ol>
    </details>
  )
}

function Stopped({ entry, r }: { entry: Entry; r: AskOut }) {
  const { ask, busy } = useSession()
  const last = r.attempts[r.attempts.length - 1]
  const byGuard = last?.stage === 'guard'
  const rephrase = suggestRephrase(entry.question, last?.error ?? r.error)
  return (
    <>
      <p className="m-0 flex items-center gap-2 text-sm font-semibold text-plum">
        {byGuard ? <LockIcon /> : <StopIcon />}
        {byGuard
          ? `Blocked by safety check after ${plural(r.attempts.length, 'attempt')} · nothing ran`
          : `Stopped after ${plural(r.attempts.length, 'attempt')} · database rejected the SQL`}
      </p>
      <Sentence>{last?.error ?? r.error ?? 'No query produced.'}</Sentence>
      {r.explanation && <p className="m-0 text-sm text-ink2">{r.explanation}</p>}
      {rephrase && (
        <div className="flex flex-col gap-2">
          <span className="text-[13px] text-ink2">Suggested query</span>
          <div className="flex flex-wrap gap-3">
            <button type="button" className={btnPrimary} disabled={busy} onClick={() => void ask(rephrase)}>
              {rephrase}
              <ArrowRight />
            </button>
          </div>
        </div>
      )}
      <StoppedSql r={r} />
    </>
  )
}

function Clarify({ entry, r }: { entry: Entry; r: AskOut }) {
  const { ask, busy } = useSession()
  const [reply, setReply] = useState('')
  const q = r.clarifying_question ?? 'Clarification needed.'
  const choices = deriveChoices(q)
  const send = (text: string) => ask(`${entry.question} (${text})`)
  return (
    <>
      <Sentence>{q}</Sentence>
      {choices.length > 0 && (
        <div role="group" aria-label="Options" className="flex flex-col gap-2">
          {choices.map((c) => (
            <button
              key={c}
              type="button"
              disabled={busy}
              onClick={() => void send(c)}
              className="flex min-h-[56px] w-full items-center justify-between gap-4 rounded border border-rule2 bg-white px-5 text-left"
            >
              <span className="font-semibold">{c}</span>
              <Chevron className="text-accent" />
            </button>
          ))}
        </div>
      )}
      <form
        className="flex flex-col gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (reply.trim()) void send(reply.trim())
        }}
      >
        <label htmlFor={`reply-${entry.id}`} className="text-[13px] text-ink3">
          {choices.length > 0 ? 'Or enter a different answer.' : 'Enter an answer.'} No SQL run yet.
        </label>
        <div className="flex gap-2">
          <input
            id={`reply-${entry.id}`}
            value={reply}
            onChange={(e) => setReply(e.target.value)}
            className="min-h-[44px] min-w-0 flex-1 rounded border border-rule3 bg-white px-3"
          />
          <button type="submit" className={btnPrimary} disabled={busy || !reply.trim()}>
            Submit answer
          </button>
        </div>
      </form>
    </>
  )
}

function Refused({ r }: { r: AskOut }) {
  return (
    <>
      <p className="m-0 flex items-center gap-2 text-sm font-semibold text-plum">
        <StopIcon />Request declined{r.refusal_category ? ` · ${humanize(r.refusal_category)}` : ''}
      </p>
      <Sentence>{r.error ?? r.explanation ?? 'Request declined by the model.'}</Sentence>
      <p className="m-0 text-sm text-ink2">Scope: card-transaction data. Ask about transactions, merchants, cards or fraud patterns.</p>
    </>
  )
}

/** A question about the data or the method: answered from the schema notes, no SQL. */
function Explained({ r }: { r: AskOut }) {
  const label = useModelLabel(r.model)
  return (
    <>
      <p className="m-0 flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-[13px] text-ink2">
        <CheckIcon className="text-accent" />
        <span>
          About the data and method · no SQL run · answered in {fmtSeconds(r.latency_ms)} · {label}
          {r.replayed && (r.hand_authored ? ' · hand-authored demo response' : ' · recorded response')}
        </span>
      </p>
      <Finding text={r.explanation} />
    </>
  )
}

function Unanswerable({ r }: { r: AskOut }) {
  return (
    <>
      <p className="m-0 flex items-center gap-2 text-sm font-semibold text-ink2">
        <StopIcon />Not in the data · no SQL run
      </p>
      <Sentence>{r.missing ?? 'The data does not hold what this question needs.'}</Sentence>
      {r.explanation && <p className="m-0 text-sm text-ink2">{r.explanation}</p>}
    </>
  )
}

function Failure({ entry }: { entry: Entry }) {
  const e = entry.error!
  if (e.code === 'llm_unavailable') {
    return (
      <>
        <p className="m-0 flex items-center gap-2 text-sm font-semibold text-plum"><StopIcon />No model available</p>
        <Sentence>Language model unreachable. SQL cannot be generated.</Sentence>
        <p className="m-0 text-sm text-ink2">
          Set <Code>ANTHROPIC_API_KEY</Code> in <Code>.env</Code> and restart the API, or set{' '}
          <Code>FSM_LLM_MODE=replay</Code> to use recorded responses. {e.reason}
        </p>
      </>
    )
  }
  if (e.code === 'no_recording') {
    return (
      <>
        <p className="m-0 flex items-center gap-2 text-sm font-semibold text-plum"><StopIcon />Replay · not recorded</p>
        <Sentence>{e.reason}</Sentence>
        <ReplayQuestions className="text-sm text-ink2" />
        <p className="m-0 text-sm text-ink2">
          To answer any question, set <Code>ANTHROPIC_API_KEY</Code> in <Code>.env</Code> with{' '}
          <Code>FSM_LLM_MODE=live</Code> and restart the API.
        </p>
      </>
    )
  }
  return (
    <>
      <p className="m-0 flex items-center gap-2 text-sm font-semibold text-plum"><StopIcon />Request failed</p>
      <Sentence>{e.reason}</Sentence>
    </>
  )
}

function NoRows({ r }: { r: AskOut }) {
  const text = findingOf(r)
  return (
    <>
      <div className="flex flex-wrap items-baseline gap-x-6 gap-y-2">
        <span className="font-serif text-[72px] font-medium leading-none">0</span>
        <p className="m-0 min-w-[260px] flex-1 font-serif text-2xl leading-[1.4] [text-wrap:pretty]">
          {text || 'No rows matched.'}
        </p>
      </div>
      <p className="m-0 text-sm text-ink2">Query ran in {fmtSeconds(r.query_ms)} and returned no rows. Review the assumptions below or relax a filter.</p>
    </>
  )
}

export function AnswerCard({ entry, index }: { entry: Entry; index: number }) {
  const { ask, setRerun, investigation, busy } = useSession()
  const [editRunning, setEditRunning] = useState(false) // a "Run edited SQL" request is in flight
  const navigate = useNavigate()
  const win = useWindows()
  const r = entry.result
  const headId = `q${entry.id}`
  const shown = entry.rerun ?? r

  const body = () => {
    if (entry.state === 'pending') return <Working entry={entry} />
    if (entry.state === 'error') return <Failure entry={entry} />
    if (!r) return null
    if (r.status === 'needs_clarification') return <Clarify entry={entry} r={r} />
    if (r.status === 'unanswerable') return <Unanswerable r={r} />
    if (r.status === 'explained') {
      return (
        <>
          {entry.reused && <ReusedStrip entry={entry} reused={entry.reused} editRunning={editRunning} />}
          <Explained r={r} />
        </>
      )
    }
    if (r.status === 'refused') return <Refused r={r} />
    if (r.status === 'failed') return <Stopped entry={entry} r={r} />
    // ok
    const text = findingOf(r)
    const empty = (shown?.row_count ?? 0) === 0
    // The finding, grounding and rule handoff come from the model's query. Once the FSM edits the
    // SQL and the result changes, they no longer describe what is shown (review, 2026-12-06).
    const edited = isEdited(entry)
    return (
      <>
        {entry.reused ? <ReusedStrip entry={entry} reused={entry.reused} editRunning={editRunning} /> : <Meta r={r} />}
        {edited && (
          <p className="m-0 text-[13px] font-semibold text-plum">
            Original interpretation: this finding describes the model&apos;s query, not your edited
            SQL.{' '}
            {empty ? 'Your edited SQL returned no rows.' : 'The chart and rows below are from your edit.'}
          </p>
        )}
        {empty && !edited ? <NoRows r={r} /> : text && <Finding text={text} />}
        {!edited && <Grounding g={r.grounding} />}
        {!empty && shown && (
          <HeroChart data={shown} title={questionTitle(entry.question)} baseRate={r.base_rate} />
        )}
        <Assumptions
          assumptions={r.assumptions}
          disabled={busy}
          onChange={(o, n) => void ask(reaskQuestion(entry.question, o, n))}
        />
        {!empty && (
          <section
            aria-labelledby={`next${entry.id}`}
            className="flex flex-wrap items-center gap-x-8 gap-y-5 rounded bg-accent px-8 py-7 text-white"
          >
            <div className="flex min-w-0 flex-[1_1_360px] flex-col gap-1.5">
              <h3 id={`next${entry.id}`} className="m-0 font-serif text-[26px] font-medium leading-[1.2]">
                Create a rule
              </h3>
              <p className="m-0 text-[15px] text-[#E4F0EA]">
                {edited
                  ? 'The finding is from the original query, not your edit. Ask a follow-up about the edited result to get a finding you can turn into a rule.'
                  : `Draft a rule from this finding and score it on the discovery (${win.discovery}) and holdout (${win.holdout}) windows.`}
              </p>
            </div>
            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                disabled={edited}
                className="inline-flex min-h-[48px] items-center gap-2 rounded bg-white px-[22px] font-semibold text-accent disabled:cursor-not-allowed disabled:opacity-60"
                onClick={() =>
                  navigate('/rules', {
                    state: {
                      insight: text || entry.question,
                      contextSql: r.sql,
                      fromQuestion: questionTitle(entry.question),
                      fromNumber: index + 1,
                      investigationId: investigation.id,
                      investigationTitle: investigation.title,
                    },
                  })
                }
              >
                Create rule from finding
                <ArrowRight />
              </button>
              <button
                type="button"
                className="min-h-[48px] rounded border border-[#9CCBBB] bg-transparent px-[18px] font-medium text-white"
                onClick={() => document.getElementById('composer-q')?.focus()}
              >
                Ask follow-up
              </button>
            </div>
          </section>
        )}
        <HowIGotThis key={r.sql ?? ''} result={r} rerun={entry.rerun} onRerun={(q) => setRerun(entry.id, q)} onRunning={setEditRunning} locked={entry.reused?.again === 'running'} />
      </>
    )
  }

  return (
    <article aria-labelledby={headId} className="flex flex-col gap-7">
      <header className="flex flex-col gap-2.5">
        <Eyebrow>{pad(index + 1)} · QUESTION</Eyebrow>
        <QuestionHeading id={headId}>
          <span className="whitespace-pre-line">{entry.question}</span>
        </QuestionHeading>
      </header>
      <div className={`flex flex-col ${entry.state === 'done' && r?.status === 'ok' ? 'gap-7' : 'gap-4'}`}>{body()}</div>
    </article>
  )
}

/** One-line entry for an earlier question; expands to the full answer. */
export function EarlierEntry({ entry, index, open, onToggle }: { entry: Entry; index: number; open: boolean; onToggle: () => void }) {
  const r = entry.result
  const finding = r ? splitFinding(findingOf(r))[0] : entry.state === 'pending' ? 'In progress' : (entry.error?.reason ?? '')
  const rows = entry.rerun?.row_count ?? r?.row_count ?? 0
  const meta = r
    ? r.status === 'ok'
      ? `${plural(rows, 'row')}${entry.rerun && entry.rerun.sql !== r.sql ? ' · edited' : ''}`
      : r.status.replace('_', ' ')
    : entry.state === 'pending'
      ? ''
      : 'error'
  return (
    <li className="border-b border-rule">
      <button
        type="button"
        aria-expanded={open}
        onClick={onToggle}
        className="grid min-h-[52px] w-full grid-cols-[36px_minmax(0,1fr)_auto] items-baseline gap-3 border-0 bg-transparent py-3 text-left"
      >
        <span className="font-mono text-xs text-ink3">{pad(index + 1)}</span>
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="font-semibold">{questionTitle(entry.question)}</span>
          <span className="font-serif text-[17px] text-ink2">{finding}</span>
        </span>
        <span className="whitespace-nowrap text-[13px] text-ink3">{meta}</span>
      </button>
      {open && (
        <div className="pb-8 pl-[48px] max-sm:pl-0">
          <AnswerCard entry={entry} index={index} />
        </div>
      )}
    </li>
  )
}
