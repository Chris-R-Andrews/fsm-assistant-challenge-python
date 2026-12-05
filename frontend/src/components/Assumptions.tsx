import { useState } from 'react'

const chip =
  'inline min-h-0 rounded-sm border-0 border-b-2 border-dotted border-accent bg-tint px-0.5 font-[inherit] text-[inherit] leading-[inherit] text-accentDeep'

/**
 * "What I assumed": the model's assumptions as one sentence whose values are inline buttons.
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
        What I assumed
      </h3>
      <p className="m-0 font-serif text-[20px] leading-[1.6] [text-wrap:pretty]">
        I assumed{' '}
        {assumptions.map((a, i) => (
          <span key={i}>
            {i > 0 && (i === assumptions.length - 1 ? ', and ' : ', ')}
            {editing === i ? (
              <input
                autoFocus
                aria-label={`Change assumption: ${a}`}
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
                  setDraft(a.replace(/[.\s]+$/, ''))
                  setEditing(i)
                }}
              >
                {a.replace(/[.\s]+$/, '')}
              </button>
            )}
          </span>
        ))}
        .
      </p>
      <p className="m-0 text-[13px] text-ink3">
        Change an underlined value and press Enter; I’ll ask the question again with it.
      </p>
    </section>
  )
}

/** The question sent when an assumption is changed (also added to `history` by the session). */
export function reaskQuestion(question: string, oldValue: string, newValue: string): string {
  return `${question}\n\nChange of assumption: instead of "${oldValue.replace(/[.\s]+$/, '')}", use "${newValue}".`
}
