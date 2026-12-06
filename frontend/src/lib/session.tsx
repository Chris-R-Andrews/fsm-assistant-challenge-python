import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { api, ApiError } from '../api/client'
import type { AskOut, ContextTurn, QueryOut } from '../api/types'

export interface Entry {
  id: number
  question: string
  model: string
  state: 'pending' | 'done' | 'error'
  result?: AskOut
  error?: ApiError
  /** Result of a hand-edited rerun through POST /api/query, replacing the shown rows. */
  rerun?: QueryOut
  startedAt: number
}

interface SessionValue {
  entries: Entry[]
  ask: (question: string) => Promise<void>
  setRerun: (id: number, q: QueryOut) => void
  model: string
  setModel: (id: string) => void
  costUsd: number
  questions: number
}

const Ctx = createContext<SessionValue | null>(null)

/** How many earlier answered questions are sent as `history` with a follow-up. */
const HISTORY_TURNS = 5

export function SessionProvider({ children }: { children: ReactNode }) {
  const [entries, setEntries] = useState<Entry[]>([])
  const queryClient = useQueryClient()
  const [picked, setPicked] = useState<string | null>(null)
  const ref = useRef<Entry[]>([])
  ref.current = entries
  const nextId = useRef(1)

  const models = useModels()
  const model = picked ?? models.data?.default ?? 'claude-sonnet-5-5'

  const patch = useCallback((id: number, p: Partial<Entry>) => {
    setEntries((es) => es.map((e) => (e.id === id ? { ...e, ...p } : e)))
  }, [])

  const ask = useCallback(
    async (question: string) => {
      const q = question.trim()
      if (!q) return
      const history: ContextTurn[] = ref.current
        .filter((e) => e.state === 'done' && e.result?.status === 'ok' && e.result.sql)
        .slice(-HISTORY_TURNS)
        .map((e) => ({ question: e.question, sql: e.rerun?.sql ?? e.result?.sql }))
      const id = nextId.current++
      setEntries((es) => [...es, { id, question: q, model, state: 'pending', startedAt: Date.now() }])
      try {
        const result = await api.ask({ question: q, model, history })
        patch(id, { state: 'done', result })
        void queryClient.invalidateQueries({ queryKey: ['spend'] }) // the header's all-time spend
      } catch (e) {
        patch(id, {
          state: 'error',
          error: e instanceof ApiError ? e : new ApiError(0, 'unknown', String(e)),
        })
      }
    },
    [model, patch, queryClient],
  )

  const value = useMemo<SessionValue>(
    () => ({
      entries,
      ask,
      setRerun: (id, rerun) => patch(id, { rerun }),
      model,
      setModel: setPicked,
      costUsd: entries.reduce((s, e) => s + (e.result?.usage.cost_usd ?? 0), 0),
      questions: entries.length,
    }),
    [entries, ask, patch, model],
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
