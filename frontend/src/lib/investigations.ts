import type { ApiError } from '../api/client'
import type { AskOut, ContextTurn, QueryOut } from '../api/types'

/** Investigations are Explore sessions saved in this browser (T-73): there is no save endpoint. */
export const INVESTIGATIONS_KEY = 'fsm.investigations.v1'
/** Saved copies keep at most this many rows per answer; `row_count` stays the true count. */
export const SAVED_ROW_CAP = 200
const TITLE_MAX = 60
const SUGGESTIONS_MAX = 5
const SUGGEST_MIN_CHARS = 3

/** Set on an entry made from an earlier answer without calling the model (T-79). */
export interface Reused {
  fromId: string
  fromTitle: string
  /** When the earlier answer was asked (epoch ms). */
  at: number
  model: string
  /** `running`: the SQL is being re-run for fresh rows; `failed`: the saved rows are shown (`note` says why). */
  status: 'running' | 'done' | 'failed'
  note?: string
  /** "Ask the model again" in flight, or failed (`againNote`): the reused answer stays shown meanwhile. Not saved. */
  again?: 'running' | 'failed'
  againNote?: string
}

export interface Entry {
  /** Unique across investigations and tabs (see `newEntryId`). */
  id: string
  question: string
  model: string
  state: 'pending' | 'done' | 'error'
  result?: AskOut
  error?: ApiError
  /** Result of a hand-edited rerun through POST /api/query, replacing the shown rows. */
  rerun?: QueryOut
  /** Whether that rerun's result differs from the model's answer, decided when it ran (stored rows
   * are capped or dropped, so they cannot be compared later). Older saves lack it: see `isEdited`. */
  rerunChanged?: boolean
  startedAt: number
  /** Last change to this entry (answer, rerun, replace); the newer copy wins when two tabs hold it. */
  updatedAt?: number
  /** The `history` sent with the question; a reuse is only valid against the identical list. */
  history: ContextTurn[]
  reused?: Reused
}

export interface Investigation {
  id: string
  /** The first question shortened, or the user's own (`renamed`); '' before any question. */
  title: string
  renamed?: boolean
  /** When the title / archived flag last changed: each merges between tabs by its own stamp. */
  titleAt?: number
  archivedAt?: number
  createdAt: number
  updatedAt: number
  archived: boolean
  entries: Entry[]
}

export const newEntryId = () => `e${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`

export const newId = () => `i${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`

export function blankInvestigation(): Investigation {
  const now = Date.now()
  return { id: newId(), title: '', titleAt: now, archivedAt: now, createdAt: now, updatedAt: now, archived: false, entries: [] }
}

/** The first question as a title: whitespace collapsed, cut at a word near 60 characters. */
export function titleFrom(question: string): string {
  const q = question.replace(/\s+/g, ' ').trim()
  if (q.length <= TITLE_MAX) return q
  const cut = q.slice(0, TITLE_MAX - 1)
  const space = cut.lastIndexOf(' ')
  return `${(space > TITLE_MAX / 2 ? cut.slice(0, space) : cut).replace(/[\s,;:.–-]+$/, '')}…`
}

export const titleOf = (inv: Pick<Investigation, 'title'>) => inv.title || 'New investigation'

/** The question as compared for reuse: trimmed, spaces collapsed, lower case, no trailing "?". */
export const normQuestion = (q: string) => q.trim().replace(/\s+/g, ' ').toLowerCase().replace(/\s*\?+$/, '')

const historyKey = (h: ContextTurn[]) => JSON.stringify(h.map((t) => [t.question, t.sql ?? null]))

/** How many earlier answered questions are sent as `history` with a follow-up. */
export const HISTORY_TURNS = 5

/** The last answered turns sent as `history` with a follow-up (the rerun SQL if the user edited it). */
export function historyOf(entries: Entry[]): ContextTurn[] {
  return entries
    .filter((e) => e.state === 'done' && e.result?.status === 'ok' && e.result.sql)
    .slice(-HISTORY_TURNS)
    .map((e) => ({ question: e.question, sql: e.rerun?.sql ?? e.result?.sql }))
}

export const costOf = (entries: Entry[]) => entries.reduce((s, e) => s + (e.result?.usage.cost_usd ?? 0), 0)

// ---- Storage -------------------------------------------------------------------------------

export interface StoreData {
  investigations: Investigation[]
  currentId: string | null
}

function capRows<T extends { rows: unknown[] }>(r: T): T {
  return r.rows.length > SAVED_ROW_CAP ? { ...r, rows: r.rows.slice(0, SAVED_ROW_CAP) } : r
}

const isDone = (e: Entry) => e.state === 'done' && !!e.result

/** Has at least one finished answer: only these are saved, listed and announced as saved. */
export const isSaved = (i: Investigation) => i.entries.some(isDone)
/** Waiting for the model: a new question, or a reused answer being asked again. */
export const isBusyEntry = (e: Entry) => e.state === 'pending' || e.reused?.again === 'running'
const stampOf = (e: Entry) => e.updatedAt ?? e.startedAt

/** Keeps `keepId`, saved ones and ones still waiting for an answer; drops empty or all-failed ones. */
export const prune = (invs: Investigation[], keepId: string) =>
  invs.filter((i) => i.id === keepId || isSaved(i) || i.entries.some(isBusyEntry))

/** Archived investigations beyond the newest this many keep their questions and SQL but not their rows. */
export const KEEP_ARCHIVED_ROWS = 20

/** Only finished answers are saved, rows capped; an investigation with no finished answer is not saved. */
export function toStored(invs: Investigation[]): Investigation[] {
  return invs.filter(isSaved).map((i) => ({
    ...i,
    entries: i.entries.filter(isDone).map((e) => ({
      ...e,
      result: capRows(e.result!),
      rerun: e.rerun && capRows(e.rerun),
      // A re-run or a repeat question still in flight is saved as the saved rows it would otherwise show.
      reused:
        e.reused && {
          ...e.reused,
          again: undefined,
          againNote: undefined,
          ...(e.reused.status === 'running' && { status: 'failed' as const, note: 'the re-run did not finish' }),
        },
    })),
  }))
}

/** Drops the rows of archived investigations beyond the newest `keep` (question, SQL and `row_count` stay). */
export function trimArchived(invs: Investigation[], keep: number): Investigation[] {
  const stale = new Set(
    invs
      .filter((i) => i.archived)
      .sort((a, b) => b.updatedAt - a.updatedAt)
      .slice(keep)
      .map((i) => i.id),
  )
  if (!stale.size) return invs
  return invs.map((i) =>
    stale.has(i.id)
      ? { ...i, entries: i.entries.map((e) => ({ ...e, result: e.result && { ...e.result, rows: [] }, rerun: e.rerun && { ...e.rerun, rows: [] } })) }
      : i,
  )
}

/**
 * Stores written before string ids and stamps: entries get unique string ids and default stamps.
 * Deterministic, so every load (and every tab) derives the same ids from the same stored data.
 */
function migrate(i: Investigation): Investigation {
  const seen = new Set<string>()
  return {
    ...i,
    titleAt: i.titleAt ?? i.updatedAt,
    archivedAt: i.archivedAt ?? i.updatedAt,
    entries: (i.entries ?? []).map((e, n) => {
      let id = typeof e.id === 'string' ? e.id : `${i.id}-m${e.id}`
      if (seen.has(id)) id = `${id}-${n}`
      seen.add(id)
      return { ...e, id, updatedAt: e.updatedAt ?? e.startedAt }
    }),
  }
}

export function loadStore(): StoreData {
  try {
    const parsed = JSON.parse(localStorage.getItem(INVESTIGATIONS_KEY) ?? 'null')
    if (parsed && Array.isArray(parsed.investigations)) {
      return { investigations: parsed.investigations.map(migrate), currentId: parsed.currentId ?? null }
    }
  } catch {
    /* unreadable or blocked storage: start empty */
  }
  return { investigations: [], currentId: null }
}

/** The newer of two copies of one entry; on a tie the finished one, else mine. */
const newerEntry = (m: Entry, o: Entry) => {
  const d = stampOf(o) - stampOf(m)
  return d > 0 || (d === 0 && m.state !== 'done' && o.state === 'done') ? o : m
}

/**
 * One investigation seen by two tabs. Entries merge by id, the newer copy of each winning; the
 * title and the archived flag each merge by their own stamp, so an unrelated change in the other
 * tab never reverts a rename or an archive. `null` when nothing in `o` is news.
 */
function mergeInvestigation(m: Investigation, o: Investigation): Investigation | null {
  let changed = false
  const entries = m.entries.map((e) => {
    const x = o.entries.find((y) => y.id === e.id)
    // An answer in flight here is not replaced: its completion would overwrite the merge anyway.
    const pick = x && !isBusyEntry(e) && e.reused?.status !== 'running' ? newerEntry(e, x) : e
    if (pick !== e) changed = true
    return pick
  })
  for (const e of o.entries) {
    if (!m.entries.some((x) => x.id === e.id)) {
      entries.push(e)
      changed = true
    }
  }
  const title = (o.titleAt ?? 0) > (m.titleAt ?? 0) ? o : m
  const archived = (o.archivedAt ?? 0) > (m.archivedAt ?? 0) ? o : m
  if (title !== m || archived !== m || o.updatedAt > m.updatedAt) changed = true
  if (!changed) return null
  entries.sort((a, b) => a.startedAt - b.startedAt)
  return {
    ...m,
    title: title.title,
    renamed: title.renamed,
    titleAt: title.titleAt,
    archived: archived.archived,
    archivedAt: archived.archivedAt,
    updatedAt: Math.max(m.updatedAt, o.updatedAt),
    entries,
  }
}

/**
 * Combines this tab's investigations with what another tab saved: ones this tab lacks are added,
 * the rest merged per `mergeInvestigation`. Nothing is replaced wholesale. Returns `mine` itself
 * when nothing changed.
 */
export function mergeStored(mine: Investigation[], stored: Investigation[]): Investigation[] {
  let changed = false
  const out = mine.map((m) => {
    const o = stored.find((x) => x.id === m.id)
    const merged = o && mergeInvestigation(m, o)
    if (!merged) return m
    changed = true
    return merged
  })
  const added = stored.filter((o) => !mine.some((m) => m.id === o.id))
  return changed || added.length ? [...out, ...added] : mine
}

/**
 * Writes this tab's investigations merged with what is already stored (another tab may have
 * saved some), then trims old archived rows when the browser refuses. Returns false when storage
 * refused (quota, blocked): memory keeps working.
 */
export function saveStore(invs: Investigation[], currentId: string): boolean {
  const merged = mergeStored(toStored(invs), loadStore().investigations)
  for (const keep of [KEEP_ARCHIVED_ROWS, 0]) {
    try {
      const data: StoreData = { investigations: trimArchived(merged, keep), currentId }
      localStorage.setItem(INVESTIGATIONS_KEY, JSON.stringify(data))
      return true
    } catch {
      /* try again with less */
    }
  }
  return false
}

// ---- Reuse and suggestions (T-79) ---------------------------------------------------------

export interface Match {
  inv: Investigation
  entry: Entry
}

export interface Suggestion extends Match {
  /** Can be answered from the saved answer without a model call. */
  reusable: boolean
}

const reusableStatus = (e: Entry) => e.result?.status === 'ok' || e.result?.status === 'explained'

/** Same question, model and history as the earlier answer was asked with, and an answer worth reusing. */
function canReuse(e: Entry, q: string, model: string, key: string): boolean {
  return reusableStatus(e) && e.model === model && normQuestion(e.question) === q && !!e.history && historyKey(e.history) === key
}

const doneEntries = (invs: Investigation[]): Match[] =>
  invs
    .flatMap((inv) => inv.entries.filter((e) => e.state === 'done' && e.result).map((entry) => ({ inv, entry })))
    .sort((a, b) => b.entry.startedAt - a.entry.startedAt)

export function findReusable(question: string, model: string, history: ContextTurn[], invs: Investigation[]): Match | null {
  const q = normQuestion(question)
  const key = historyKey(history)
  return doneEntries(invs).find((m) => canReuse(m.entry, q, model, key)) ?? null
}

/** "Asked before": saved questions from every investigation (archived too) containing every typed word. */
export function suggest(text: string, model: string, history: ContextTurn[], invs: Investigation[]): Suggestion[] {
  if (text.trim().length < SUGGEST_MIN_CHARS) return []
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  const key = historyKey(history)
  const byQuestion = new Map<string, Suggestion>()
  for (const m of doneEntries(invs)) {
    const lower = m.entry.question.toLowerCase()
    if (!words.every((w) => lower.includes(w))) continue
    const q = normQuestion(m.entry.question)
    const s = { ...m, reusable: canReuse(m.entry, q, model, key) }
    const have = byQuestion.get(q)
    // Newest first, but a reusable answer beats a newer one that cannot be reused.
    if (!have || (s.reusable && !have.reusable)) byQuestion.set(q, s)
  }
  return [...byQuestion.values()].sort((a, b) => b.entry.startedAt - a.entry.startedAt).slice(0, SUGGESTIONS_MAX)
}

/** Whether the FSM's edited SQL gave a different result from the model's (not just new SQL text). */
export function isEdited(e: Entry): boolean {
  if (!e.result || !e.rerun || e.rerun.sql === e.result.sql) return false
  return e.rerunChanged ?? true
}

/** Whether a rerun's result differs from the answer it replaces, compared in full when it runs. */
export function resultChanged(result: AskOut | undefined, q: QueryOut): boolean {
  if (!result || q.sql === result.sql) return false
  return JSON.stringify([q.columns, q.rows]) !== JSON.stringify([result.columns, result.rows])
}

