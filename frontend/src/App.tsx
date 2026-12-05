import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense, useState, type ReactNode } from 'react'
import { Route, Routes } from 'react-router-dom'
import { Shell } from './components/Shell'
import { SessionProvider } from './lib/session'

// Routes load on demand, so the first paint only carries the shell and the page being opened.
const Explore = lazy(() => import('./pages/Explore'))
const Rules = lazy(() => import('./pages/Rules'))
const Evals = lazy(() => import('./pages/Evals'))

export function makeQueryClient() {
  return new QueryClient({
    defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 }, mutations: { retry: false } },
  })
}

/** Providers shared by the app and the tests (which pass their own client and router). */
export function Providers({ client, children }: { client?: QueryClient; children: ReactNode }) {
  const [qc] = useState(() => client ?? makeQueryClient())
  return (
    <QueryClientProvider client={qc}>
      <SessionProvider>{children}</SessionProvider>
    </QueryClientProvider>
  )
}

function Page({ children }: { children: ReactNode }) {
  return (
    <Suspense fallback={<main className="mx-auto w-full max-w-col flex-1 px-6 pt-12 text-sm text-ink3" role="status">Loading</main>}>
      {children}
    </Suspense>
  )
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Page><Explore /></Page>} />
        <Route path="rules" element={<Page><Rules /></Page>} />
        <Route path="evals" element={<Page><Evals /></Page>} />
        <Route path="*" element={<Page><Explore /></Page>} />
      </Route>
    </Routes>
  )
}
