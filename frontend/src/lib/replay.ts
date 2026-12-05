import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'

/** Questions that have a recorded answer; empty unless the API runs in replay mode. */
export function useReplayQuestions(enabled: boolean): string[] {
  const q = useQuery({
    queryKey: ['replay-questions'],
    queryFn: api.replayQuestions,
    enabled,
    staleTime: Infinity,
    retry: false,
  })
  return enabled ? (q.data?.questions ?? []) : []
}
