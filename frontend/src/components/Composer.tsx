import { useMemo, useState } from 'react'
import { fmtDay } from '../lib/format'
import { titleOf } from '../lib/investigations'
import { useModels, useSession } from '../lib/session'
import { useWindows } from '../lib/windows'
import { ArrowUp, linkBtn } from './ui'

// Each has a demo recording (tests/fixtures/record_demo.py), as do the follow-up chips after
// it, so they also work in replay mode. Change one here and the demo set must change with it
// (tests/test_fixtures_current.py checks the list).
const STARTERS = [
  'How many transactions are there of each type?',
  'What is the fraud rate by card brand?',
  'Which merchant categories had the highest fraud rate in Jan–Jul 2019?',
]

const escapeRe = (w: string) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** The question with the typed words wrapped in <mark>. */
function Marked({ text, words }: { text: string; words: string[] }) {
  if (!words.length) return <>{text}</>
  const parts = text.split(new RegExp(`(${words.map(escapeRe).join('|')})`, 'i'))
  return (
    <>
      {parts.map((p, i) => (i % 2 ? <mark key={i}>{p}</mark> : p))}
    </>
  )
}

/** Pinned question box: follow-up suggestions, the question, the model picker, Ask. */
export function Composer({ hasAnswers }: { hasAnswers: boolean }) {
  const { ask, reuse, suggest, model, setModel, entries } = useSession()
  const [text, setText] = useState('')
  const models = useModels()
  const win = useWindows()
  const busy = entries.some((e) => e.state === 'pending')

  // "Asked before" combobox (T-79): suggestions from every saved investigation.
  const [active, setActive] = useState(-1)
  const [closed, setClosed] = useState(false)
  const found = useMemo(() => suggest(text), [suggest, text])
  const open = !closed && found.length > 0
  const words = useMemo(() => text.trim().split(/\s+/).filter(Boolean), [text])

  const edit = (v: string) => {
    setText(v)
    setActive(-1)
    setClosed(false)
  }
  const submit = () => {
    const q = text.trim()
    if (!q || busy) return
    edit('')
    void ask(q, { allowReuse: true })
  }
  const pick = (i: number) => {
    const s = found[i]
    if (!s || busy) return
    if (s.reusable) {
      edit('')
      reuse(s)
    } else {
      edit(s.entry.question)
    }
    setClosed(true)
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
        <div className="relative flex items-end gap-3 rounded-md border border-[#9AA39D] bg-white py-2.5 pl-[18px] pr-2.5 max-sm:flex-wrap">
          {open && (
            <ul
              id="composer-asked"
              role="listbox"
              aria-label="Asked before"
              className="absolute inset-x-0 bottom-full z-10 m-0 mb-2 flex list-none flex-col rounded-md border border-rule2 bg-white p-0 shadow-lg"
            >
              <li role="presentation" className="px-4 pb-1 pt-2.5 text-xs font-semibold uppercase tracking-[0.04em] text-ink3">
                Asked before
              </li>
              {found.map((s, i) => (
                <li
                  key={s.entry.id + s.inv.id}
                  id={`composer-asked-${i}`}
                  role="option"
                  aria-selected={i === active}
                  // mouse down, not click: the textarea blur would close the list first
                  onMouseDown={(e) => {
                    e.preventDefault()
                    pick(i)
                  }}
                  className={`flex cursor-pointer items-baseline justify-between gap-4 px-4 py-2.5 ${i === active ? 'bg-well' : ''}`}
                >
                  <span className="flex min-w-0 flex-col">
                    <span className="font-serif text-[17px]"><Marked text={s.entry.question} words={words} /></span>
                    <span className="text-xs text-ink3">
                      {titleOf(s.inv)} · {fmtDay(s.entry.startedAt)}{s.inv.archived ? ' · archived' : ''}
                    </span>
                  </span>
                  {s.reusable && <span className="whitespace-nowrap text-xs font-semibold text-accent">Reuse · no model call</span>}
                </li>
              ))}
            </ul>
          )}
          <label htmlFor="composer-q" className="sr-only">Question</label>
          <textarea
            id="composer-q"
            rows={2}
            value={text}
            role="combobox"
            aria-multiline="true"
            aria-autocomplete="list"
            aria-expanded={open}
            aria-controls="composer-asked"
            aria-activedescendant={open && active >= 0 ? `composer-asked-${active}` : undefined}
            onChange={(e) => edit(e.target.value)}
            onBlur={() => setClosed(true)}
            onKeyDown={(e) => {
              if (open && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
                e.preventDefault()
                const n = found.length
                setActive((a) => (e.key === 'ArrowDown' ? (a + 1) % n : (a - 1 + n) % n))
              } else if (e.key === 'Escape' && open) {
                e.preventDefault()
                setClosed(true)
              } else if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault()
                if (open && active >= 0) pick(active)
                else submit()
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
