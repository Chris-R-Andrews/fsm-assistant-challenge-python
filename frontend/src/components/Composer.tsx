import { useState } from 'react'
import { useModels, useSession } from '../lib/session'
import { useWindows } from '../lib/windows'
import { ArrowUp, linkBtn } from './ui'

// Each has a demo recording (tests/fixtures/demo_scenarios.py), as do the follow-up chips after
// it, so they also work in replay mode. Change one here and the demo set must change with it
// (tests/test_fixtures_current.py checks the list).
const STARTERS = [
  'How many transactions are there of each type?',
  'What is the fraud rate by card brand?',
  'Which merchant categories had the highest fraud rate in Jan–Jul 2019?',
]

/** Pinned question box: follow-up suggestions, the question, the model picker, Ask. */
export function Composer({ hasAnswers }: { hasAnswers: boolean }) {
  const { ask, model, setModel, entries } = useSession()
  const [text, setText] = useState('')
  const models = useModels()
  const win = useWindows()
  const busy = entries.some((e) => e.state === 'pending')

  const submit = () => {
    const q = text.trim()
    if (!q || busy) return
    setText('')
    void ask(q)
  }
  const suggestions = hasAnswers ? [`Does it hold in ${win.holdoutShort}?`, 'Break down by month'] : STARTERS

  return (
    <div className="sticky bottom-0 border-t border-rule bg-paper">
      <form
        aria-label="Ask a question"
        className="mx-auto flex max-w-col flex-col gap-2.5 px-6 pb-5 pt-4"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 text-[13px] text-ink2">
          <span>{hasAnswers ? 'Follow-ups:' : 'Suggested:'}</span>
          {suggestions.map((s) => (
            <button key={s} type="button" className={linkBtn} disabled={busy} onClick={() => void ask(s)}>
              {s}
            </button>
          ))}
        </div>
        <div className="flex items-end gap-3 rounded-md border border-[#9AA39D] bg-white py-2.5 pl-[18px] pr-2.5 max-sm:flex-wrap">
          <label htmlFor="composer-q" className="sr-only">Question</label>
          <textarea
            id="composer-q"
            rows={2}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                submit()
              }
            }}
            placeholder="Enter a question in plain English"
            className="min-w-0 flex-1 resize-none border-0 max-sm:basis-full bg-transparent py-1.5 font-serif text-[19px] leading-[1.4] outline-offset-4"
          />
          <div className="flex items-center gap-2 max-sm:w-full max-sm:justify-between">
            <label htmlFor="composer-model" className="sr-only">Model</label>
            <select
              id="composer-model"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              className="min-h-[44px] rounded border border-rule bg-white px-2 text-[13px]"
            >
              {(models.data?.models ?? [{ id: model, label: model }]).map((m) => (
                <option key={m.id} value={m.id}>{m.label}</option>
              ))}
            </select>
            <button
              type="submit"
              disabled={busy || !text.trim()}
              className="inline-flex min-h-[44px] items-center gap-2 rounded bg-accent px-5 font-semibold text-white disabled:opacity-50"
            >
              Ask
              <ArrowUp />
            </button>
          </div>
        </div>
      </form>
    </div>
  )
}
