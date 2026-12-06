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
  loadStore,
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
}

interface SessionValue {
  /** The current investigation's entries. */
  entries: Entry[]
  investigation: Investigation
  /** Saved investigations (at least one answer), newest first; archived ones included. */
  investigations: Investigation[]
  notice: Notice | null
  /** With `allowReuse`, an identical earlier answer is reused instead of calling the model (T-79). */
  ask: (question: string, opts?: AskOpts) => Promise<void>
  reuse: (s: Match) => void
  suggest: (text: string) => Suggestion[]
  newInvestigation: () => void
  openInvestigation: (id: string) => void
  setArchived: (id: string, archived: boolean) => void
  rename: (title: string) => void
  setRerun: (id: number, q: QueryOut) => void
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
function initStore(): Store {
  const s = loadStore()
  if (s.currentId && s.investigations.some((i) => i.id === s.currentId)) {
    return { invs: s.investigations, currentId: s.currentId }
  }
  const fresh = blankInvestigation()
  return { invs: [fresh, ...s.investigations], currentId: fresh.id }
}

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
  const nextId = useRef(1 + Math.max(0, ...store.invs.flatMap((i) => i.entries.map((e) => e.id))))

  const models = useModels()
  const model = picked ?? models.data?.default ?? 'claude-sonnet-5-5'

  // Save after every change; a refused write (quota, blocked storage) leaves the in-memory copy working.
  useEffect(() => {
    saveStore(store.invs, store.currentId)
  }, [store])

  const current = store.invs.find((i) => i.id === store.currentId) ?? store.invs[0]

  const updateInv = useCallback((id: string, fn: (i: Investigation) => Investigation) => {
    setStore((s) => ({ ...s, invs: s.invs.map((i) => (i.id === id ? fn(i) : i)) }))
  }, [])

  const patch = useCallback(
    (invId: string, id: number, p: Partial<Entry> | ((e: Entry) => Partial<Entry>)) => {
      updateInv(invId, (i) => ({
        ...i,
        updatedAt: Date.now(),
        entries: i.entries.map((e) => (e.id === id ? { ...e, ...(typeof p === 'function' ? p(e) : p) } : e)),
      }))
    },
    [updateInv],
  )

  /** Appends an entry; the first one titles the investigation, and asking in an archived one unarchives it. */
  const addEntry = useCallback(
    (invId: string, entry: Entry) => {
      setNotice(null)
      updateInv(invId, (i) => ({
        ...i,
        archived: false,
        updatedAt: Date.now(),
        title: i.entries.length === 0 && !i.renamed ? titleFrom(entry.question) : i.title,
        entries: [...i.entries, entry],
      }))
    },
    [updateInv],
  )

  /** Switches to `id`, dropping the one left if it never got a question. */
  const switchTo = useCallback((id: string) => {
    setStore((s) => ({ currentId: id, invs: s.invs.filter((i) => i.id === id || i.entries.length > 0) }))
  }, [])

  const startReuse = useCallback(
    (m: Match, question: string) => {
      const { inv: from, entry: src } = m
      const saved = src.result!
      const inv = ref.current.invs.find((i) => i.id === ref.current.currentId)!
      const id = nextId.current++
      const sql = saved.sql
      addEntry(inv.id, {
        id,
        question: question.trim(),
        model: src.model,
        state: 'done',
        // Nothing was spent on this one; the rows are replaced below when the SQL re-runs.
        result: { ...saved, usage: zeroUsage(saved) },
        startedAt: Date.now(),
        history: historyOf(inv.entries),
        reused: { fromId: from.id, fromTitle: titleOf(from), at: src.startedAt, model: src.model, status: sql ? 'running' : 'done' },
      })
      if (!sql) return
      api.query(sql).then(
        (q) =>
          patch(inv.id, id, (e) => ({
            result: { ...e.result!, columns: q.columns, rows: q.rows, row_count: q.row_count, truncated: q.truncated, limit_added: q.limit_added, query_ms: q.query_ms },
            reused: { ...e.reused!, status: 'done' },
          })),
        (err) => patch(inv.id, id, (e) => ({ reused: { ...e.reused!, status: 'failed', note: errorReason(err) } })),
      )
    },
    [addEntry, patch],
  )

  const ask = useCallback(
    async (question: string, opts?: AskOpts) => {
      const q = question.trim()
      if (!q) return
      const inv = ref.current.invs.find((i) => i.id === ref.current.currentId)!
      const history = opts?.history ?? historyOf(inv.entries)
      if (opts?.allowReuse) {
        const m = findReusable(q, model, history, ref.current.invs)
        if (m) return startReuse(m, q)
      }
      const id = nextId.current++
      addEntry(inv.id, { id, question: q, model, state: 'pending', startedAt: Date.now(), history })
      try {
        const result = await api.ask({ question: q, model, history })
        patch(inv.id, id, { state: 'done', result })
        void queryClient.invalidateQueries({ queryKey: ['spend'] }) // the header's all-time spend
      } catch (e) {
        patch(inv.id, id, {
          state: 'error',
          error: e instanceof ApiError ? e : new ApiError(0, 'unknown', String(e)),
        })
      }
    },
    [model, patch, addEntry, startReuse, queryClient],
  )

  const reuse = useCallback((m: Match) => startReuse(m, m.entry.question), [startReuse])

  const suggest = useCallback(
    (text: string) => suggestFrom(text, model, historyOf(current.entries), store.invs),
    [model, current.entries, store.invs],
  )

  const leave = (archived: boolean) => {
    const old = ref.current.invs.find((i) => i.id === ref.current.currentId)!
    if (old.entries.length === 0) return
    const fresh = blankInvestigation()
    setNotice({ id: old.id, title: titleOf(old), archived })
    setStore((s) => ({
      currentId: fresh.id,
      invs: [fresh, ...s.invs.map((i) => (i.id === old.id ? { ...i, archived: archived || i.archived } : i))],
    }))
  }

  const value = useMemo<SessionValue>(
    () => ({
      entries: current.entries,
      investigation: current,
      investigations: store.invs.filter((i) => i.entries.length > 0).sort((a, b) => b.updatedAt - a.updatedAt),
      notice,
      ask,
      reuse,
      suggest,
      newInvestigation: () => leave(false),
      openInvestigation: (id) => {
        setNotice(null)
        if (id !== ref.current.currentId) switchTo(id)
      },
      setArchived: (id, archived) => {
        if (archived && id === ref.current.currentId) return leave(true)
        updateInv(id, (i) => ({ ...i, archived }))
      },
      rename: (title) => {
        const t = title.trim()
        updateInv(ref.current.currentId, (i) => ({
          ...i,
          title: t || (i.entries[0] ? titleFrom(i.entries[0].question) : ''),
          renamed: !!t,
        }))
      },
      setRerun: (id, rerun) => patch(ref.current.currentId, id, { rerun }),
      model,
      setModel: setPicked,
      costUsd: costOf(current.entries),
      questions: current.entries.length,
    }),
    // `leave` only reads refs and stable setters.
    [store, current, notice, ask, reuse, suggest, patch, updateInv, switchTo, model],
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
