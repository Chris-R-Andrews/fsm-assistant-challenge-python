import { useEffect, useId, useRef, useState } from 'react'
import { fmtCost, fmtDay, plural } from '../lib/format'
import { costOf, titleOf, type Investigation } from '../lib/investigations'
import { useRuleBook } from '../lib/rulebook'
import { useSession } from '../lib/session'
import { ArchiveIcon, btnSmall, CheckIcon, Chevron, PlusIcon } from './ui'

const matches = (i: Investigation, q: string) =>
  !q || titleOf(i).toLowerCase().includes(q) || i.entries.some((e) => e.question.toLowerCase().includes(q))

/** "Investigations · N" drop-down under the title: switch, search, archive, unarchive. */
export function InvestigationSwitcher() {
  const { investigations, investigation, saveFailed, newInvestigation, openInvestigation, setArchived } = useSession()
  const { rules } = useRuleBook()
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [showArchived, setShowArchived] = useState(false)
  const wrap = useRef<HTMLDivElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const listId = useId()

  const active = investigations.filter((i) => !i.archived)
  const archived = investigations.filter((i) => i.archived)
  const q = query.trim().toLowerCase()
  const shown = (showArchived ? [...active, ...archived] : active).filter((i) => matches(i, q))

  const close = (refocus = false) => {
    setOpen(false)
    setQuery('')
    if (refocus) trigger.current?.focus()
  }

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) close()
    }
    document.addEventListener('mousedown', onDown)
    return () => document.removeEventListener('mousedown', onDown)
  }, [open])

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') {
      e.stopPropagation()
      close(true)
    } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const items = [...(wrap.current?.querySelectorAll<HTMLElement>('[role="option"], input[type="search"]') ?? [])]
      const at = items.indexOf(document.activeElement as HTMLElement)
      const next = items[(at + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]
      if (next) {
        e.preventDefault()
        next.focus()
      }
    }
  }

  const detail = (i: Investigation) =>
    [
      fmtDay(i.createdAt),
      plural(i.entries.length, 'question'),
      plural(rules.filter((r) => r.investigationId === i.id).length, 'rule'),
      fmtCost(costOf(i.entries)),
    ].join(' · ')

  return (
    <div ref={wrap} className="relative" onKeyDown={onKeyDown}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          ref={trigger}
          type="button"
          aria-haspopup="listbox"
          aria-expanded={open}
          aria-controls={listId}
          onClick={() => (open ? close() : setOpen(true))}
          className="inline-flex min-h-[44px] items-center gap-2 rounded border border-rule3 bg-transparent px-3 text-[14px] font-medium"
        >
          Investigations · {active.length}
          <Chevron size={14} style={{ transform: open ? 'rotate(-90deg)' : 'rotate(90deg)' }} />
        </button>
        <button type="button" className={`${btnSmall} min-h-[44px]`} onClick={() => newInvestigation()}>
          <PlusIcon size={14} />
          New investigation
        </button>
      </div>

      {open && (
        <div className="absolute left-0 top-full z-20 mt-2 flex w-[480px] max-w-[calc(100vw-48px)] flex-col rounded-md border border-rule2 bg-white shadow-lg">
          <button
            type="button"
            className="flex min-h-[44px] items-center gap-2 border-0 border-b border-rule bg-transparent px-4 text-left text-[14px] font-semibold text-accent"
            onClick={() => {
              newInvestigation()
              close()
            }}
          >
            <PlusIcon size={14} />
            New investigation
          </button>
          <div className="border-b border-rule p-3">
            <label htmlFor="inv-search" className="sr-only">Find by title or question</label>
            <input
              id="inv-search"
              type="search"
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Find by title or question"
              className="min-h-[40px] w-full rounded border border-rule3 bg-white px-3 text-[14px]"
            />
          </div>
          <ul id={listId} role="listbox" aria-label="Investigations" className="m-0 max-h-[320px] list-none overflow-y-auto p-0">
            {shown.length === 0 && (
              <li role="presentation" className="px-4 py-3 text-[13px] text-ink3">
                {q ? 'No matches.' : 'No saved investigations yet.'}
              </li>
            )}
            {shown.map((i) => {
              const current = i.id === investigation.id
              return (
                <li key={i.id} role="presentation" className={`flex items-center gap-1 border-b border-rule pr-2 ${current ? 'bg-well' : ''}`}>
                  <button
                    type="button"
                    role="option"
                    aria-selected={current}
                    onClick={() => {
                      openInvestigation(i.id)
                      close(true)
                    }}
                    className="flex min-h-[56px] min-w-0 flex-1 items-center gap-2 border-0 bg-transparent px-4 py-2 text-left"
                  >
                    <span className="flex min-w-0 flex-1 flex-col">
                      <span className="overflow-hidden text-ellipsis whitespace-nowrap font-semibold">{titleOf(i)}</span>
                      <span className="text-xs text-ink3">{detail(i)}</span>
                    </span>
                    {current && <CheckIcon className="shrink-0 text-accent" />}
                  </button>
                  {i.archived ? (
                    <button type="button" className={btnSmall} onClick={() => setArchived(i.id, false)}>
                      Unarchive<span className="sr-only"> {titleOf(i)}</span>
                    </button>
                  ) : (
                    <button
                      type="button"
                      aria-label={`Archive ${titleOf(i)}`}
                      onClick={() => setArchived(i.id, true)}
                      className="inline-flex min-h-[36px] min-w-[36px] items-center justify-center border-0 bg-transparent text-ink3 hover:text-ink"
                    >
                      <ArchiveIcon />
                    </button>
                  )}
                </li>
              )
            })}
          </ul>
          <div className="flex items-center justify-between gap-3 px-4 py-2.5 text-[13px] text-ink3">
            {saveFailed ? <span className="font-semibold text-plum">Not saved: browser storage is full</span> : <span>Saved in this browser</span>}
            <button
              type="button"
              aria-pressed={showArchived}
              onClick={() => setShowArchived((v) => !v)}
              className="border-0 bg-transparent p-0 font-medium text-accent underline underline-offset-[3px]"
            >
              {showArchived ? 'Hide archived' : `Show archived (${archived.length})`}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
