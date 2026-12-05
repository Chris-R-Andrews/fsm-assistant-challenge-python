import { useQuery } from '@tanstack/react-query'
import { api } from '../api/client'
import { windowLabel, windowLabelYear } from './format'

/** The text used until `GET /api/schema` answers (and when it fails): the standard split. */
export const FALLBACK_WINDOWS = {
  discovery: 'Jan–Jul 2019',
  holdout: 'Aug–Oct 2019',
  discoveryShort: 'Jan–Jul',
  holdoutShort: 'Aug–Oct',
  span: 'Jan–Oct 2019',
}

export type WindowLabels = typeof FALLBACK_WINDOWS

/** Scoring-window labels from the API's schema (`windows`), with the standard split as fallback. */
export function useWindows(): WindowLabels {
  const schema = useQuery({ queryKey: ['schema'], queryFn: api.schema, staleTime: Infinity, retry: false })
  const w = schema.data?.windows
  if (!w) return FALLBACK_WINDOWS
  return {
    discovery: windowLabelYear(w.discovery),
    holdout: windowLabelYear(w.holdout),
    discoveryShort: windowLabel(w.discovery),
    holdoutShort: windowLabel(w.holdout),
    span: windowLabelYear({ start: w.discovery.start, end_exclusive: w.holdout.end_exclusive }),
  }
}
