import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../api/client'
import { AnswerCard, EarlierEntry } from '../components/AnswerCard'
import { Composer } from '../components/Composer'
import { windowLabel } from '../lib/format'
import { useSession } from '../lib/session'

function investigationTitle(): string {
  return `Investigation, ${new Date().toLocaleDateString('en-GB', { day: 'numeric', month: 'long' })}`
}

export default function Explore() {
  const { entries } = useSession()
  const [expanded, setExpanded] = useState<number | null>(null)
  const schema = useQuery({ queryKey: ['schema'], queryFn: api.schema, staleTime: Infinity, retry: false })
  const w = schema.data?.windows
  const span = w ? `${windowLabel({ start: w.discovery.start, end_exclusive: w.holdout.end_exclusive })} ${w.discovery.start.slice(0, 4)}` : ''

  const earlier = entries.slice(0, -1)
  const latest = entries[entries.length - 1]

  return (
    <>
      <main className="mx-auto flex w-full max-w-col flex-1 flex-col gap-10 px-6 pb-10 pt-12">
        <section aria-labelledby="case-title" className="flex flex-col gap-4">
          <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
            <h1 id="case-title" className="m-0 font-serif text-[40px] font-medium leading-[1.1] tracking-[-0.02em]">
              {investigationTitle()}
            </h1>
            <span className="text-[13px] text-ink3">Read-only · card transactions{span && ` · ${span}`}</span>
          </div>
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
      <Composer hasAnswers={entries.length > 0} />
    </>
  )
}
