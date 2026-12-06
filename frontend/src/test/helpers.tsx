import { render } from '@testing-library/react'
import { vi } from 'vitest'
import { MemoryRouter, type InitialEntry } from 'react-router-dom'
import { AppRoutes, Providers, makeQueryClient } from '../App'
import * as fx from '../fixtures'

type Handler = (body: unknown, url: string) => { status?: number; body: unknown } | Promise<{ status?: number; body: unknown }>
export type Routes = Record<string, Handler | { status?: number; body: unknown }>

export const calls: { url: string; method: string; body: unknown; headers: Record<string, string> }[] = []

/** Default responses for the endpoints every page touches. */
export const baseRoutes: Routes = {
  'GET /api/health': { body: fx.healthLive },
  'GET /api/models': { body: fx.modelsOut },
  'GET /api/schema': { body: fx.schemaOut },
  'POST /api/events': { body: null },
  'GET /api/replay/questions': { body: fx.replayQuestions },
  'GET /api/spend': { body: fx.spendOut },
  'GET /api/evals/latest': { status: 404, body: { detail: { error: 'no_eval_results', reason: 'No eval run found.' } } },
  'POST /api/query': (body) => {
    const sql = (body as { sql: string }).sql
    if (/^delete/i.test(sql.trim())) return { status: 400, body: fx.errQueryGuard }
    return { body: fx.queryResult }
  },
}

/** Replaces fetch with a router over `routes` ("METHOD /path" -> response or function). */
export function mockApi(routes: Routes) {
  calls.length = 0
  const all = { ...baseRoutes, ...routes }
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      const method = init?.method ?? 'GET'
      const body = init?.body ? JSON.parse(init.body as string) : undefined
      calls.push({ url, method, body, headers: (init?.headers ?? {}) as Record<string, string> })
      const h = all[`${method} ${url}`]
      if (!h) throw new Error(`No mock for ${method} ${url}`)
      const result = typeof h === 'function' ? h(body, url) : h
      // A request with a timeout signal rejects when aborted, as the real fetch does.
      const abort =
        init?.signal &&
        new Promise<never>((_, rej) => {
          const fail = () => rej(new DOMException('aborted', 'AbortError'))
          if (init.signal!.aborted) fail()
          else init.signal!.addEventListener('abort', fail, { once: true })
        })
      const r = await (abort ? Promise.race([result, abort]) : result)
      const status = r.status ?? 200
      return new Response(JSON.stringify(r.body), { status, headers: { 'content-type': 'application/json' } })
    }),
  )
}

export const askCalls = () => calls.filter((c) => c.url === '/api/ask')

export function renderApp(entry: InitialEntry = '/') {
  return render(
    <MemoryRouter initialEntries={[entry]}>
      <Providers client={makeQueryClient()}>
        <AppRoutes />
      </Providers>
    </MemoryRouter>,
  )
}
