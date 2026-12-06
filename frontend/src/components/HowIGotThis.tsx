import { useMutation } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, errorReason } from '../api/client'
import type { AskOut, QueryOut } from '../api/types'
import { useModelLabel } from '../lib/session'
import { fmtCost, fmtInt, fmtSeconds, plural } from '../lib/format'
import { highlightSql, prettySql } from '../lib/sql'
import { DataTable } from './DataTable'
import { btnPrimary, btnGhost, btnSmall, Chevron, CopyButton, EditIcon, Tabs } from './ui'

const MAX_ATTEMPTS = 3

export function attemptsSummary(a: Pick<AskOut, 'attempts' | 'status'>): string {
  const n = a.attempts.length
  if (n === 0) return 'no SQL generated'
  if (a.status !== 'ok') return `${n} of ${MAX_ATTEMPTS} · all stopped`
  if (n === 1) return `1 of ${MAX_ATTEMPTS} · no repair needed`
  return `repaired on attempt ${n} of ${MAX_ATTEMPTS}`
}

type Tab = 'sql' | 'table' | 'run'

export function HowIGotThis({
  result,
  rerun,
  onRerun,
  locked = false,
  onRunning,
}: {
  result: AskOut
  rerun?: QueryOut
  onRerun: (q: QueryOut) => void
  /** The answer is being asked again: its SQL cannot be edited meanwhile (the new answer would drop the edit). */
  locked?: boolean
  /** Reports whether a "Run edited SQL" request is in flight. */
  onRunning?: (running: boolean) => void
}) {
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<Tab>('sql')
  const [editing, setEditing] = useState(false)
  const shown = rerun ?? result
  const sql = rerun?.sql ?? result.sql ?? ''
  const [draft, setDraft] = useState(sql)

  const run = useMutation({
    mutationFn: (s: string) => api.query(s, result.sql ?? undefined),
    onSuccess: (q) => {
      onRerun(q)
      setEditing(false)
    },
  })

  useEffect(() => onRunning?.(run.isPending), [run.isPending, onRunning])

  const latency = rerun ? rerun.query_ms : result.latency_ms
  const summary = [
    'SQL',
    `${fmtInt(shown.row_count)} row${shown.row_count === 1 ? '' : 's'}`,
    fmtSeconds(latency),
    rerun ? 'edited' : fmtCost(result.usage.cost_usd),
  ].join(' · ')

  return (
    <section className="flex flex-col border-y border-rule">
      <button
        type="button"
        aria-expanded={open}
        aria-controls="how"
        onClick={() => setOpen(!open)}
        className="flex min-h-[56px] w-full flex-wrap items-center gap-x-4 gap-y-1.5 border-0 bg-transparent py-2 text-left"
      >
        <span className="inline-flex items-center gap-2 font-semibold">
          <Chevron style={{ transform: open ? 'rotate(90deg)' : undefined }} />
          Query details
        </span>
        <span className="ml-auto text-[13px] text-ink3">{summary}</span>
      </button>
      {open && (
        <div id="how" className="flex flex-col gap-4 pb-6">
          <Tabs
            label="Detail"
            value={tab}
            onChange={setTab}
            tabs={[['sql', 'SQL'], ['table', 'Table'], ['run', 'Run details']]}
          />

          {tab === 'sql' && (
            <div className="flex flex-col gap-2.5">
              <div className="flex flex-wrap items-center gap-2 text-[13px] text-ink2">
                <span>
                  One read-only SELECT{shown.limit_added ? ' · row limit added' : ''}
                  {rerun ? ' · edited' : ''}
                </span>
                <span className="ml-auto flex gap-2">
                  <CopyButton text={sql} label="Copy SQL" />
                  {!editing && (
                    <button
                      type="button"
                      className={btnSmall}
                      disabled={locked}
                      onClick={() => {
                        setDraft(sql)
                        setEditing(true)
                      }}
                    >
                      <EditIcon />
                      Edit and rerun
                    </button>
                  )}
                </span>
              </div>
              {!editing ? (
                <pre className="m-0 overflow-x-auto rounded bg-well px-5 py-[18px] font-mono text-[13px] leading-[1.65]">
                  <code>{highlightSql(prettySql(sql))}</code>
                </pre>
              ) : (
                <>
                  <label htmlFor="sql-edit" className="text-[13px] text-ink2">
                    Edited SQL passes the same safety check before it runs.
                  </label>
                  <textarea
                    id="sql-edit"
                    rows={12}
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                    spellCheck={false}
                    className="resize-y rounded border border-accent bg-white px-[18px] py-4 font-mono text-[13px] leading-[1.65]"
                  />
                  {run.error && (
                    <p role="alert" className="m-0 text-sm font-semibold text-plum">
                      {errorReason(run.error)}
                    </p>
                  )}
                  <div className="flex gap-2">
                    <button type="button" className={`${btnPrimary} !min-h-[40px]`} disabled={run.isPending || locked || !draft.trim()} onClick={() => run.mutate(draft)}>
                      {run.isPending ? 'Running…' : 'Run edited SQL'}
                    </button>
                    <button type="button" className={`${btnGhost} !min-h-[40px]`} onClick={() => { setEditing(false); run.reset() }}>
                      Cancel
                    </button>
                  </div>
                </>
              )}
            </div>
          )}

          {tab === 'table' && (
            <DataTable
              columns={shown.columns}
              rows={shown.rows}
              caption={`${fmtInt(shown.row_count)} rows · ${shown.truncated ? 'truncated at the row limit' : 'not truncated'} · query ${fmtSeconds(rerun ? rerun.query_ms : result.query_ms)}`}
            />
          )}

          {tab === 'run' && <RunDetails result={result} rerun={rerun} />}
        </div>
      )}
    </section>
  )
}

function RunDetails({ result, rerun }: { result: AskOut; rerun?: QueryOut }) {
  const u = result.usage
  const label = useModelLabel(result.model)
  const items: [string, string][] = [
    ['Model', label],
    ['Attempts', attemptsSummary(result)],
    ['Time', `${fmtSeconds(result.latency_ms)} total · query ${fmtSeconds(result.query_ms)}`],
    ['Cost', `${fmtCost(u.cost_usd)} · ${plural(u.calls, 'model call')}`],
    [
      'Tokens',
      `${fmtInt(u.input_tokens + u.cache_read_input_tokens + u.cache_creation_input_tokens)} in (${fmtInt(u.cache_read_input_tokens)} cached) · ${fmtInt(u.output_tokens)} out`,
    ],
    ['Rows', `${fmtInt((rerun ?? result).row_count)} · ${(rerun ?? result).limit_added ? 'LIMIT added' : 'no LIMIT added'}`],
  ]
  return (
    <>
      <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(min(220px,100%),1fr))] gap-x-8 gap-y-5">
        {items.map(([k, v]) => (
          <div key={k} className="flex flex-col gap-0.5">
            <dt className="text-[13px] text-ink3">{k}</dt>
            <dd className="m-0 font-semibold">{v}</dd>
          </div>
        ))}
      </dl>
      {result.attempts.length > 1 && (
        <ol className="m-0 flex list-none flex-col gap-2 p-0 text-[13px] text-ink2">
          {result.attempts.map((a, i) => (
            <li key={i}>
              <strong className="font-semibold text-ink">Attempt {i + 1}</strong>
              {a.error ? <span className="text-plum"> · {a.stage ?? 'error'}: {a.error}</span> : ' · ran'}
            </li>
          ))}
        </ol>
      )}
      {result.replayed && <p className="m-0 text-xs text-ink3">{result.hand_authored ? 'Hand-authored demo response: cost is a placeholder; time excludes the model.' : 'Replayed response: cost is the recorded value; time excludes the model.'}</p>}
    </>
  )
}
