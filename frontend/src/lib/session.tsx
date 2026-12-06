import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { api, ApiError, errorReason } from '../api/client'
import type { AskOut, ContextTurn, QueryOut } from '../api/types'
import {
  blankInvestigation,
  costOf,
  findReusable,
  historyOf,
  INVESTIGATIONS_KEY,
  isBusyEntry,
  isSaved,
  loadStore,
  mergeStored,
  newEntryId,
  prune,
  resultChanged,
  saveStore,
  suggest as suggestFrom,
  titleFrom,
  titleOf,
  type Entry,
  type Investigation,
  type Match,
  type Suggestion,
} from './investigations'

export type { Entry } from './investigations'

/** The strip after "New investigation" (or archiving the open one): where the old one went. */
export interface Notice {
  id: string
  title: string
  archived: boolean
}

interface AskOpts {
  allowReuse?: boolean
  /** Ask with these turns instead of the investigation's ("Ask the model again" repeats the original). */
  history?: ContextTurn[]
  /** Ask with this model instead of the picker's. */
  model?: string
  /** Put the new answer in this entry's place instead of adding one (its question and position stay). */
  replaceId?: string
}

interface SessionValue {
  /** The current investigation's entries. */
  entries: Entry[]
  investigation: Investigation
  /** Saved investigations (at least one answer), newest first; archived ones included. */
  investigations: Investigation[]
  notice: Notice | null
  /** A model call is in flight in any investigation (a new question or an ask-again): asking is locked. */
  busy: boolean
  /** The browser refused the last save (storage full or blocked): nothing is kept past this page. */
  saveFailed: boolean
  /** The typed text exactly matches an answer that can be reused without a model call. */
  canReuse: (text: string) => boolean
  /** With `allowReuse`, an identical earlier answer is reused instead of calling the model (T-79). */
  ask: (question: string, opts?: AskOpts) => Promise<void>
  reuse: (s: Match) => void
  suggest: (text: string) => Suggestion[]
  newInvestigation: () => void
  openInvestigation: (id: string) => void
  setArchived: (id: string, archived: boolean) => void
  rename: (title: string) => void
  setRerun: (id: string, q: QueryOut) => void
  model: string
  setModel: (id: string) => void
  costUsd: number
  questions: number
}

const Ctx = createContext<SessionValue | null>(null)

interface Store {
  invs: Investigation[]
  currentId: string
}

/** Reopens the investigation that was open at the last save, else starts an empty one. */
const currentOf = (s: Store) => s.invs.find((i) => i.id === s.currentId) ?? s.invs[0]

function initStore(): Store {
  const s = loadStore()
  if (s.currentId && s.investigations.some((i) => i.id === s.currentId)) {
    return { invs: s.investigations, currentId: s.currentId }
  }
  const fresh = blankInvestigation()
  return { invs: [fresh, ...s.investigations], currentId: fresh.id }
}

/** Asking in an archived investigation unarchives it (stamped, so other tabs follow). */
const unarchived = (i: Investigation, now: number) => (i.archived ? { archived: false, archivedAt: now } : {})

const zeroUsage = (u: AskOut) => ({
  ...u.usage,
  input_tokens: 0,
  output_tokens: 0,
  cache_creation_input_tokens: 0,
  cache_read_input_tokens: 0,
  cost_usd: 0,
  calls: 0,
})

export function SessionProvider({ children }: { children: ReactNode }) {
  const [store, setStore] = useState(initStore)
  const [notice, setNotice] = useState<Notice | null>(null)
  const queryClient = useQueryClient()
  const [picked, setPicked] = useState<string | null>(null)
  const ref = useRef(store)
  ref.current = store

  const models = useModels()
  const model = picked ?? models.data?.default ?? 'claude-sonnet-5-5'

  // Save after every change; a refused write (quota, blocked storage) leaves the in-memory copy working.
  const [saveFailed, setSaveFailed] = useState(false)
  useEffect(() => {
    setSaveFailed(!saveStore(store.invs, store.currentId))
  }, [store])

  // Another tab saved: add its investigations and entries. The open investigation is merged, never replaced.
  useEffect(() => {
    const onStorage = (e: StorageEvent) => {
      if (e.key !== null && e.key !== INVESTIGATIONS_KEY) return
      setStore((s) => {
        const invs = mergeStored(s.invs, loadStore().investigations)
        return invs === s.invs ? s : { ...s, invs }
      })
    }
    window.addEventListener('storage', onStorage)
    return () => window.removeEventListener('storage', onStorage)
  }, [])

  const current = currentOf(store)

  const updateInv = useCallback((id: string, fn: (i: Investigation) => Investigation) => {
    setStore((s) => ({ ...s, invs: s.invs.map((i) => (i.id === id ? fn(i) : i)) }))
  }, [])

  /**
   * Changes one entry and stamps it. An empty patch changes nothing, and one that only touches
   * transient flags (`reused.again`, `againNote`: never saved) does not stamp, so neither can
   * win a cross-tab merge with data that is not new.
   */
  const patch = useCallback((invId: string, id: string, p: Partial<Entry> | ((e: Entry) => Partial<Entry>)) => {
    setStore((s) => {
      const e = s.invs.find((i) => i.id === invId)?.entries.find((x) => x.id === id)
      if (!e) return s
      const upd = typeof p === 'function' ? p(e) : p
      if (!Object.keys(upd).length) return s
      const next = { ...e, ...upd }
      const base = (r?: Entry['reused']) => JSON.stringify(r && { ...r, again: undefined, againNote: undefined })
      const transient = Object.keys(upd).every((k) => k === 'reused') && base(next.reused) === base(e.reused)
      const now = Date.now()
      return {
        ...s,
        invs: s.invs.map((i) =>
          i.id !== invId
            ? i
            : { ...i, ...(!transient && { updatedAt: now }), entries: i.entries.map((x) => (x.id === id ? { ...next, ...(!transient && { updatedAt: now }) } : x)) },
        ),
      }
    })
  }, [])

  /** Appends an entry; the first one titles the investigation, and asking in an archived one unarchives it. */
  const addEntry = useCallback(
    (invId: string, entry: Entry) => {
      setNotice(null)
      const now = Date.now()
      updateInv(invId, (i) => ({
        ...i,
        ...unarchived(i, now),
        updatedAt: now,
        ...(i.entries.length === 0 && !i.renamed && { title: titleFrom(entry.question), titleAt: now }),
        entries: [...i.entries, entry],
      }))
    },
    [updateInv],
  )

  /** Switches to a known `id`, dropping the one left if it never got an answer. */
  const switchTo = useCallback((id: string) => {
    setStore((s) => (s.invs.some((i) => i.id === id) ? { currentId: id, invs: prune(s.invs, id) } : s))
  }, [])

  const startReuse = useCallback(
    (m: Match, question: string) => {
      const { inv: from, entry: src } = m
      const saved = src.result!
      const inv = currentOf(ref.current)
      const id = newEntryId()
      // An answer the user edited is reused as edited: the model's answer, shown with the user's SQL as an edit.
      const sql = src.rerun?.sql ?? saved.sql
      addEntry(inv.id, {
        id,
        question: question.trim(),
        model: src.model,
        state: 'done',
        // Nothing was spent on this one; the rows are replaced below when the SQL re-runs.
        result: { ...saved, usage: zeroUsage(saved) },
        rerun: src.rerun,
        rerunChanged: src.rerunChanged,
        startedAt: Date.now(),
        history: historyOf(inv.entries),
        reused: { fromId: from.id, fromTitle: titleOf(from), at: src.startedAt, model: src.model, status: sql ? 'running' : 'done' },
      })
      if (!sql) return
      // The entry may have been replaced ("Ask the model again") or its SQL edited before the re-run returns.
      const still = (e: Entry) => e.reused?.status === 'running'
      const unchanged = (e: Entry) => (e.rerun?.sql ?? e.result?.sql) === sql
      api.query(sql).then(
        (q) =>
          patch(inv.id, id, (e) =>
            !still(e)
              ? {}
              : {
                  ...(!unchanged(e)
                    ? {}
                    : e.rerun
                      ? { rerun: q, rerunChanged: resultChanged(e.result, q) }
                      : { result: { ...e.result!, columns: q.columns, rows: q.rows, row_count: q.row_count, truncated: q.truncated, limit_added: q.limit_added, query_ms: q.query_ms } }),
                  reused: { ...e.reused!, status: 'done' },
                },
          ),
        (err) => patch(inv.id, id, (e) => (!still(e) ? {} : { reused: { ...e.reused!, status: 'failed', note: errorReason(err) } })),
      )
    },
    [addEntry, patch],
  )

  const ask = useCallback(
    async (question: string, opts?: AskOpts) => {
      const q = question.trim()
      if (!q) return
      const inv = currentOf(ref.current)
      const history = opts?.history ?? historyOf(inv.entries)
      const useModel = opts?.model ?? model
      if (opts?.allowReuse) {
        const m = findReusable(q, model, history, ref.current.invs)
        if (m) return startReuse(m, q)
      }
      // One model call at a time, in every investigation (a reuse above only runs SQL).
      if (ref.current.invs.some((i) => i.entries.some(isBusyEntry))) return
      const replacing = opts?.replaceId !== undefined
      let rerunAtStart: Entry['rerun']
      const id = opts?.replaceId ?? newEntryId()
      if (replacing) {
        // The reused answer stays on screen, with a working line, until the fresh one is done.
        setNotice(null)
        const now = Date.now()
        updateInv(inv.id, (i) => (i.archived ? { ...i, ...unarchived(i, now), updatedAt: now } : i))
        patch(inv.id, id, (e) => ({ reused: e.reused && { ...e.reused, again: 'running', againNote: undefined } }))
        rerunAtStart = inv.entries.find((e) => e.id === id)?.rerun
      } else addEntry(inv.id, { id, question: q, model: useModel, state: 'pending', startedAt: Date.now(), history })
      try {
        const result = await api.ask({ question: q, model: useModel, history })
        if (replacing) {
          const now = Date.now()
          // A SQL edit made while this ran is kept: the fresh answer would replace it.
          const edited = ref.current.invs.find((i) => i.id === inv.id)?.entries.find((e) => e.id === id)?.rerun !== rerunAtStart
          if (edited) {
            patch(inv.id, id, (x) => (x.reused?.again === 'running' ? { reused: { ...x.reused, again: 'failed', againNote: 'Kept your edited SQL; ask again to replace it.' } } : {}))
            return
          }
          updateInv(inv.id, (i) => {
            if (!i.entries.some((e) => e.id === id && e.reused?.again === 'running')) return i
            return {
              ...i,
              updatedAt: now,
              entries: i.entries.map((e) =>
                e.id === id ? { id, question: q, model: useModel, state: 'done', result, startedAt: e.startedAt, updatedAt: now, history } : e,
              ),
            }
          })
        } else patch(inv.id, id, { state: 'done', result })
        void queryClient.invalidateQueries({ queryKey: ['spend'] }) // the header's all-time spend
      } catch (e) {
        const error = e instanceof ApiError ? e : new ApiError(0, 'unknown', String(e))
        // The server may have billed for a call the page gave up on.
        if (error.code === 'timeout') void queryClient.invalidateQueries({ queryKey: ['spend'] })
        if (replacing) patch(inv.id, id, (x) => (x.reused?.again === 'running' ? { reused: { ...x.reused, again: 'failed', againNote: `Ask again failed: ${errorReason(error)}` } } : {}))
        else patch(inv.id, id, { state: 'error', error })
      }
    },
    [model, patch, addEntry, updateInv, startReuse, queryClient],
  )

  const reuse = useCallback((m: Match) => startReuse(m, m.entry.question), [startReuse])

  const suggest = useCallback(
    (text: string) => suggestFrom(text, model, historyOf(current.entries), store.invs),
    [model, current.entries, store.invs],
  )

  const leave = (archived: boolean) => {
    const old = currentOf(ref.current)
    if (old.entries.length === 0) return
    const fresh = blankInvestigation()
    // Only a saved investigation is announced; one with just failed questions is dropped quietly.
    setNotice(isSaved(old) ? { id: old.id, title: titleOf(old), archived } : null)
    setStore((s) => ({
      currentId: fresh.id,
      invs: prune([fresh, ...s.invs.map((i) => (i.id === old.id ? { ...i, ...(archived && !i.archived && { archived, archivedAt: Date.now() }), updatedAt: Date.now() } : i))], fresh.id),
    }))
  }

  const value = useMemo<SessionValue>(
    () => ({
      entries: current.entries,
      investigation: current,
      investigations: store.invs.filter(isSaved).sort((a, b) => b.updatedAt - a.updatedAt),
      notice,
      busy: store.invs.some((i) => i.entries.some(isBusyEntry)),
      saveFailed,
      ask,
      reuse,
      suggest,
      canReuse: (text) => !!findReusable(text, model, historyOf(current.entries), store.invs),
      newInvestigation: () => leave(false),
      openInvestigation: (id) => {
        setNotice(null)
        if (id !== ref.current.currentId) switchTo(id)
      },
      setArchived: (id, archived) => {
        if (archived && id === ref.current.currentId) return leave(true)
        updateInv(id, (i) => ({ ...i, archived, archivedAt: Date.now(), updatedAt: Date.now() }))
      },
      rename: (title) => {
        const t = title.trim()
        updateInv(currentOf(ref.current).id, (i) => ({
          ...i,
          title: t || (i.entries[0] ? titleFrom(i.entries[0].question) : ''),
          renamed: !!t,
          titleAt: Date.now(),
          updatedAt: Date.now(),
        }))
      },
      setRerun: (id, rerun) => {
        const holder = ref.current.invs.find((i) => i.entries.some((e) => e.id === id))
        if (!holder) return
        patch(holder.id, id, (e) => ({ rerun, rerunChanged: resultChanged(e.result, rerun) }))
      },
      model,
      setModel: setPicked,
      costUsd: costOf(current.entries),
      questions: current.entries.length,
    }),
    // `leave` only reads refs and stable setters.
    [store, current, notice, saveFailed, ask, reuse, suggest, patch, updateInv, switchTo, model],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export function useSession(): SessionValue {
  const v = useContext(Ctx)
  if (!v) throw new Error('useSession outside SessionProvider')
  return v
}

/** `GET /api/models`, fetched once per page load and shared by every caller. */
export function useModels() {
  return useQuery({ queryKey: ['models'], queryFn: api.models, staleTime: Infinity })
}

/** The display label for a model id ("claude-sonnet-5-5" -> "Claude Sonnet 5.5"); the id if unknown. */
export function useModelLabel(id: string | null | undefined): string {
  const models = useModels()
  if (!id) return ''
  return models.data?.models.find((m) => m.id === id)?.label ?? id
}
