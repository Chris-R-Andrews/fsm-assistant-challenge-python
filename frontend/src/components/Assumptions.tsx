import { useState } from 'react'
import { capitalize } from '../lib/text'

/** An assumption without its trailing full stop or spaces. */
const trimEnd = (a: string) => a.replace(/[.\s]+$/, '')

/** Display form: trailing punctuation dropped, first letter capitalised. */
const display = (a: string) => capitalize(trimEnd(a))

const chip =
  'inline min-h-0 rounded-sm border-0 border-b-2 border-dotted border-accent bg-tint px-0.5 font-[inherit] text-[inherit] leading-[inherit] text-accentDeep'

/**
 * "Assumptions": the model's assumptions as a list whose items are inline buttons.
 * Changing one calls `onChange(old, new)`; the caller re-asks the question with the change.
 */
export function Assumptions({
  assumptions,
  onChange,
  disabled,
}: {
  assumptions: string[]
  onChange: (oldValue: string, newValue: string) => void
  disabled?: boolean
}) {
  const [editing, setEditing] = useState<number | null>(null)
  const [draft, setDraft] = useState('')
  if (assumptions.length === 0) return null

  const commit = (i: number) => {
    const v = draft.trim()
    setEditing(null)
    if (v && v !== assumptions[i]) onChange(assumptions[i], v)
  }

  return (
    <section aria-labelledby="assume" className="flex flex-col gap-2">
      <h3 id="assume" className="m-0 text-xs font-semibold uppercase tracking-[0.08em] text-ink3">
        Assumptions
      </h3>
      <ul className="m-0 flex list-none flex-col gap-1 p-0 font-serif text-[20px] leading-[1.5] [text-wrap:pretty]">
        {assumptions.map((a, i) => (
          <li key={i}>
            {editing === i ? (
              <input
                autoFocus
                aria-label={`Edit assumption: ${a}`}
                value={draft}
                size={Math.max(18, Math.min(draft.length + 2, 60))}
                onChange={(e) => setDraft(e.target.value)}
                onBlur={() => setEditing(null)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') commit(i)
                  if (e.key === 'Escape') setEditing(null)
                }}
                className="rounded-sm border border-accent bg-white px-1 font-serif text-[18px]"
              />
            ) : (
              <button
                type="button"
                className={chip}
                disabled={disabled}
                onClick={() => {
                  setDraft(trimEnd(a))
                  setEditing(i)
                }}
              >
                {display(a)}
              </button>
            )}
          </li>
        ))}
      </ul>
      <p className="m-0 text-[13px] text-ink3">
        Select an assumption to edit it. Enter re-runs the question with the change.
      </p>
    </section>
  )
}

/**
 * The question sent when an assumption is changed (also added to `history` by the session):
 * the original question, a blank line, then the change. `questionTitle` and `originalQuestion`
 * read it back.
 */
export function reaskQuestion(question: string, oldValue: string, newValue: string): string {
  return `${originalQuestion(question)}\n\nAssumption change: instead of "${trimEnd(oldValue)}", use "${newValue}".`
}

/** The question as asked, without any assumption change appended by `reaskQuestion`. */
export const originalQuestion = (q: string) => q.replace(/\n\nAssumption change: [\s\S]*$/, '')

/** The one-line form of a question, for titles and lists (line breaks become spaces). */
export const questionTitle = (q: string) => originalQuestion(q).replace(/\s*\n\s*/g, ' ').trim()
