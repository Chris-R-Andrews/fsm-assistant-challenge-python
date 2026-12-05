import type { AskOut } from '../api/types'

/** The finding sentence: the model's summary, else its explanation of the query. */
export function findingOf(a: Pick<AskOut, 'summary' | 'explanation'>): string {
  return a.summary?.trim() || a.explanation?.trim() || ''
}

/** Splits a finding into its lead sentence and the remainder. */
export function splitFinding(text: string): [string, string] {
  const m = text.match(/^(.+?[.!?])(\s+|$)([\s\S]*)$/)
  return m ? [m[1], m[3]] : [text, '']
}

/**
 * The key phrase to highlight: the first clause that contains a percent figure (at most 90
 * characters). The API does not mark key phrases, so this is a heuristic; null when none fits.
 */
export function keyPhrase(lead: string): string | null {
  for (const clause of lead.split(/(?<=[,;:])\s+/)) {
    const c = clause.replace(/[,;:.]+$/, '')
    if (/\d\s*%/.test(c) && c.length <= 90) return c
  }
  return null
}

/** "large online" -> "Large online". */
export const capitalize = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

const WRITE_VERB = /^\s*(delete|remove|drop|update|change|modify|insert|add|erase|truncate|alter)\s+/i

/** A read-only rewording of a request the safety check stopped, or null if none is obvious. */
export function suggestRephrase(question: string, error: string | null): string | null {
  if (WRITE_VERB.test(question)) return question.replace(WRITE_VERB, 'Show ').replace(/\.$/, '')
  if (error && /unknown (column|table)|no such (column|table)/i.test(error)) {
    return 'Which tables and columns are available?'
  }
  return null
}

const OTHER = /^(something|anything|other|else|another)/i

/**
 * Choices read out of a clarifying question of the form "...: a, b, or c?" or "A or B?".
 * Returns [] when the question does not enumerate options.
 */
export function deriveChoices(q: string): string[] {
  const body = q.replace(/\?\s*$/, '')
  const afterColon = body.includes(':') ? body.slice(body.lastIndexOf(':') + 1) : body
  const parts = afterColon
    .split(/,\s*(?:or\s+)?|\s+or\s+/i)
    .map((p) => p.trim())
    .filter(Boolean)
  const options = parts.filter((p) => !OTHER.test(p))
  const sane = options.length >= 2 && options.length <= 5 && options.every((p) => p.split(/\s+/).length <= 9)
  if (!sane || !body.includes(':')) return []
  return options.map(capitalize)
}
