// HAND-WRITTEN saved investigations (T-73) for tests: the `fsm.investigations.v1` storage shape,
// built from the rate answer so the answers look as the API returns them.
import type { AskOut, ContextTurn } from '../api/types'
import { INVESTIGATIONS_KEY, type Entry, type Investigation } from '../lib/investigations'
import { askRate } from './index'

export interface SavedQuestion {
  question: string
  /** The history it was asked with; [] for a first question. */
  history?: ContextTurn[]
  startedAt?: number
  result?: Partial<AskOut>
  model?: string
}

const DAY = 86_400_000
/** 2026-12-06 14:02 UTC: the fixed "now" of the saved data. */
export const T0 = Date.UTC(2026, 11, 6, 14, 2)

export function savedInvestigation(id: string, questions: SavedQuestion[], opts: Partial<Investigation> = {}): Investigation {
  const entries: Entry[] = questions.map((q, i) => ({
    id: Number(id.replace(/\D/g, '') || 1) * 100 + i + 1,
    question: q.question,
    model: q.model ?? 'claude-sonnet-5-5',
    state: 'done',
    result: { ...askRate, question: q.question, ...q.result },
    startedAt: q.startedAt ?? T0 - DAY + i * 60_000,
    history: q.history ?? [],
  }))
  return {
    id,
    title: questions[0]?.question ?? '',
    createdAt: T0 - DAY,
    updatedAt: T0 - DAY + questions.length * 60_000,
    archived: false,
    entries,
    ...opts,
  }
}

/** Writes investigations into localStorage as the app would have saved them. */
export function seedInvestigations(invs: Investigation[], currentId: string | null = null) {
  localStorage.setItem(INVESTIGATIONS_KEY, JSON.stringify({ investigations: invs, currentId }))
}
