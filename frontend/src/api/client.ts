import type {
  AskOut,
  AskRequest,
  EvalsLatest,
  Health,
  Models,
  ProposeOut,
  QueryOut,
  ReplayQuestions,
  RuleEvaluation,
  Schema,
  Spend,
} from './types'

/** An HTTP error from the API, normalised to `{error, reason}`. */
export class ApiError extends Error {
  status: number
  code: string
  reason: string
  constructor(status: number, code: string, reason: string) {
    super(reason)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.reason = reason
  }
}

/** The message to show for a failed request: the API's `reason`, else the error's text. */
export const errorReason = (e: unknown): string => (e instanceof ApiError ? e.reason : String(e))

const SESSION_KEY = 'fsm.session.v1'

/** One id per browser session (sessionStorage), sent as X-FSM-Session so usage can be grouped. */
export function sessionId(): string | null {
  try {
    let id = sessionStorage.getItem(SESSION_KEY)
    if (!id) {
      // randomUUID exists only in secure contexts (https / localhost); plain http needs a fallback
      id =
        typeof crypto.randomUUID === 'function'
          ? crypto.randomUUID()
          : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
      sessionStorage.setItem(SESSION_KEY, id)
    }
    return id
  } catch {
    return null // storage blocked: the header is simply left out
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  const session = sessionId()
  try {
    res = await fetch(path, {
      ...init,
      headers: {
        'content-type': 'application/json',
        ...(session ? { 'X-FSM-Session': session } : {}),
        ...(init?.headers ?? {}),
      },
    })
  } catch {
    throw new ApiError(0, 'network', 'API unreachable. Start it with `make api`.')
  }
  const text = await res.text()
  let body: unknown
  try {
    body = text ? JSON.parse(text) : null
  } catch {
    body = null
  }
  if (!res.ok) {
    const detail = (body as { detail?: unknown } | null)?.detail
    if (detail && typeof detail === 'object' && !Array.isArray(detail) && 'error' in detail) {
      const d = detail as { error: string; reason?: string }
      throw new ApiError(res.status, d.error, d.reason ?? d.error)
    }
    // FastAPI validation errors: detail is a list of {msg, loc, ...}
    if (Array.isArray(detail)) {
      const msg = detail.map((x: { msg?: string }) => x.msg).filter(Boolean).join('; ')
      throw new ApiError(res.status, 'validation', msg || 'Invalid request.')
    }
    throw new ApiError(res.status, 'http_error', `API returned HTTP ${res.status}.`)
  }
  return body as T
}

const post = <T>(path: string, body: unknown) =>
  request<T>(path, { method: 'POST', body: JSON.stringify(body) })

export const api = {
  health: () => request<Health>('/api/health'),
  schema: () => request<Schema>('/api/schema'),
  models: () => request<Models>('/api/models'),
  replayQuestions: () => request<ReplayQuestions>('/api/replay/questions'),
  evalsLatest: () => request<EvalsLatest>('/api/evals/latest'),
  spend: () => request<Spend>('/api/spend'),
  ask: (req: AskRequest) => post<AskOut>('/api/ask', req),
  /** `fromSql` is the answer's SQL being edited, so the server can log the edit. */
  query: (sql: string, fromSql?: string) =>
    post<QueryOut>('/api/query', { sql, from_sql: fromSql }),
  evaluateRule: (where_clause: string) =>
    post<RuleEvaluation>('/api/rules/evaluate', { where_clause }),
  /** Fire-and-forget usage event (a rule saved to the local rule book); never throws. */
  logRuleSaved: (e: {
    where_clause: string
    status: string
    precision: number | null
    recall: number | null
    alerts: number | null
  }) => post<null>('/api/events', { type: 'rule_saved', ...e }).catch(() => null),
  proposeRule: (req: { insight: string; model?: string; context_sql?: string | null }) =>
    post<ProposeOut>('/api/rules/propose', req),
}
