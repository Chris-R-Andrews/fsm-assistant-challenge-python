import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'

export type RuleStatus = 'Draft' | 'Candidate' | 'Rejected'

export interface SavedRule {
  id: string
  name: string
  where: string
  status: RuleStatus
  precision: number | null
  recall: number | null
  alerts: number | null
  note: string
  savedAt: string
  /** The investigation open when the rule was saved (T-73); older rules have none. */
  investigationId?: string
  investigationTitle?: string
}

/** The rule book is stored in localStorage: there is no save endpoint; a save is also reported as a usage event. */
export const RULEBOOK_KEY = 'fsm.rulebook.v1'

export function loadRules(): SavedRule[] {
  try {
    const raw = localStorage.getItem(RULEBOOK_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed : []
  } catch {
    return []
  }
}

function persist(rules: SavedRule[]) {
  try {
    localStorage.setItem(RULEBOOK_KEY, JSON.stringify(rules))
    window.dispatchEvent(new Event('fsm-rulebook'))
  } catch {
    /* storage full or blocked: the in-memory list still works for this visit */
  }
}

export function useRuleBook() {
  const [rules, setRules] = useState<SavedRule[]>(loadRules)
  useEffect(() => {
    const sync = () => setRules(loadRules())
    window.addEventListener('fsm-rulebook', sync)
    window.addEventListener('storage', sync)
    return () => {
      window.removeEventListener('fsm-rulebook', sync)
      window.removeEventListener('storage', sync)
    }
  }, [])

  /** Saves or updates (matched on the WHERE clause, whitespace-insensitive). */
  const save = useCallback((r: Omit<SavedRule, 'id' | 'savedAt'>) => {
    const key = r.where.replace(/\s+/g, ' ').trim()
    const current = loadRules()
    const existing = current.find((x) => x.where.replace(/\s+/g, ' ').trim() === key)
    const entry: SavedRule = {
      ...r,
      id: existing?.id ?? `r${Date.now().toString(36)}`,
      // Re-saving a rule opened from the book keeps the link it already had.
      investigationId: r.investigationId ?? existing?.investigationId,
      investigationTitle: r.investigationTitle ?? existing?.investigationTitle,
      savedAt: new Date().toISOString(),
    }
    // Every non-Rejected save is reported; the report counts distinct (session, clause).
    if (r.status !== 'Rejected') {
      void api.logRuleSaved({
        where_clause: r.where,
        status: r.status,
        precision: r.precision,
        recall: r.recall,
        alerts: r.alerts,
      })
    }
    persist(existing ? current.map((x) => (x.id === existing.id ? entry : x)) : [entry, ...current])
    return entry
  }, [])

  const remove = useCallback((id: string) => {
    persist(loadRules().filter((x) => x.id !== id))
  }, [])

  return { rules, save, remove }
}
