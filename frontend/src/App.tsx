import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Route, Routes } from 'react-router-dom'
import { Shell } from './components/Shell'
import { SessionProvider } from './lib/session'
import Evals from './pages/Evals'
import Explore from './pages/Explore'
import Rules from './pages/Rules'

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

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<Explore />} />
        <Route path="rules" element={<Rules />} />
        <Route path="evals" element={<Evals />} />
        <Route path="*" element={<Explore />} />
      </Route>
    </Routes>
  )
}
