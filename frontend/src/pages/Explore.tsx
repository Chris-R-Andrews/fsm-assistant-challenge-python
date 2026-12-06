import { useState } from 'react'
import { Link } from 'react-router-dom'
import { AnswerCard, EarlierEntry } from '../components/AnswerCard'
import { Composer } from '../components/Composer'
import { InvestigationSwitcher } from '../components/InvestigationSwitcher'
import { EditIcon, linkBtn } from '../components/ui'
import { fmtCost, fmtStamp, plural } from '../lib/format'
import { titleOf } from '../lib/investigations'
import { useRuleBook } from '../lib/rulebook'
import { useSession } from '../lib/session'
import { useWindows } from '../lib/windows'

/** The title with a pencil: Enter saves the new name, Escape cancels. */
function Title() {
  const { investigation, rename } = useSession()
  const [draft, setDraft] = useState<string | null>(null)
  const empty = !investigation.title
  if (draft !== null) {
    return (
      <input
        aria-label="Investigation title"
        autoFocus
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onBlur={() => setDraft(null)}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            rename(draft)
            setDraft(null)
          } else if (e.key === 'Escape') setDraft(null)
        }}
        className="min-h-[56px] min-w-0 flex-1 rounded border border-rule3 bg-white px-3 font-serif text-[32px] font-medium"
      />
    )
  }
  return (
    <div className="flex min-w-0 items-baseline gap-2">
      <h1
        id="case-title"
        className={`m-0 font-serif text-[40px] font-medium leading-[1.1] tracking-[-0.02em] max-sm:text-[30px] ${empty ? 'text-mute' : ''}`}
      >
        {titleOf(investigation)}
      </h1>
      {!empty && (
        <button
          type="button"
          aria-label="Rename investigation"
          onClick={() => setDraft(investigation.title)}
          className="inline-flex min-h-[36px] min-w-[36px] shrink-0 items-center justify-center border-0 bg-transparent text-ink3 hover:text-ink"
        >
          <EditIcon />
        </button>
      )}
    </div>
  )
}

function Meta() {
  const { investigation, entries, costUsd, saveFailed } = useSession()
  const { rules } = useRuleBook()
  const proposed = rules.filter((r) => r.investigationId === investigation.id).length
  if (entries.length === 0) return <p className="m-0 text-[13px] text-ink3">Saved in this browser once the first question is answered</p>
  return (
    <p className="m-0 text-[13px] text-ink3">
      Started {fmtStamp(investigation.createdAt)} · {plural(entries.length, 'question')}
      {proposed > 0 && (
        <>
          {' · '}
          <Link to="/rules#rulebook" className="text-accent">{plural(proposed, 'rule')} proposed</Link>
        </>
      )}
      {' · '}
      {fmtCost(costUsd)} ·{' '}
      {saveFailed ? <span className="font-semibold text-plum">Not saved: browser storage is full</span> : 'Saved in this browser'}
      {investigation.archived ? ' · Archived' : ''}
    </p>
  )
}

export default function Explore() {
  const { entries, notice, saveFailed, openInvestigation } = useSession()
  const [expanded, setExpanded] = useState<string | null>(null)
  const { span } = useWindows()

  const earlier = entries.slice(0, -1)
  const latest = entries[entries.length - 1]

  return (
    <>
      <main className="mx-auto flex w-full max-w-col flex-1 flex-col gap-10 px-6 pb-10 pt-12">
        <section aria-labelledby="case-title" className="flex flex-col gap-4">
          {notice && (
            <p role="status" className="m-0 flex flex-wrap items-baseline gap-x-3 gap-y-1 rounded bg-well px-4 py-2.5 text-[13px] text-ink2">
              <span>
                {saveFailed
                  ? `Not saved: browser storage is full. "${notice.title}" stays in this tab only.`
                  : `${notice.archived ? 'Archived' : 'Saved'} "${notice.title}".`}{' '}
                This one starts empty: earlier questions are not sent to the model.
              </span>
              <button type="button" className={linkBtn} onClick={() => openInvestigation(notice.id)}>Reopen it</button>
            </p>
          )}
          <InvestigationSwitcher />
          <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
            <Title />
            <span className="text-[13px] text-ink3">Read-only · card transactions · {span}</span>
          </div>
          <Meta />
          {earlier.length > 0 && (
            <ol className="m-0 flex list-none flex-col border-t border-rule p-0">
              {earlier.map((e, i) => (
                <EarlierEntry
                  key={e.id}
                  entry={e}
                  index={i}
                  open={expanded === e.id}
                  onToggle={() => setExpanded(expanded === e.id ? null : e.id)}
                />
              ))}
            </ol>
          )}
        </section>

        {latest ? (
          <AnswerCard key={latest.id} entry={latest} index={entries.length - 1} />
        ) : (
          <section className="flex max-w-[620px] flex-col gap-3">
            <p className="m-0 font-serif text-[26px] leading-[1.35]">
              Ask a question about the card transactions in plain English. Read-only SQL is generated and
              shown with each answer; patterns can be turned into fraud rules and scored.
            </p>
            <p className="m-0 text-sm text-ink2">Select a suggested question below or enter your own.</p>
          </section>
        )}
      </main>
      {/* Follow-up chips refer to an earlier result ("Does it hold…"), so they need an answer. */}
      <Composer hasAnswers={entries.some((e) => e.result?.status === 'ok')} />
    </>
  )
}
