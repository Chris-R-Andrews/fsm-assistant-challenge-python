import type { ReactNode } from 'react'

const KEYWORDS = new Set(
  (
    'SELECT FROM WHERE GROUP BY ORDER HAVING LIMIT JOIN LEFT RIGHT INNER OUTER CROSS ON AS AND OR NOT IN IS NULL ' +
    'LIKE BETWEEN CASE WHEN THEN ELSE END DISTINCT UNION ALL WITH DESC ASC COUNT SUM AVG MIN MAX ROUND CAST ' +
    'DELETE UPDATE INSERT DROP ATTACH PRAGMA OVER PARTITION EXISTS OFFSET'
  ).split(' '),
)

const TOKEN = /(--[^\n]*)|('(?:[^']|'')*')|(\b\d+(?:\.\d+)?\b)|([A-Za-z_][A-Za-z_0-9]*)/g

/** A tiny SQL highlighter: keywords, strings, numbers, comments. Not a parser. */
export function highlightSql(sql: string): ReactNode[] {
  const out: ReactNode[] = []
  let last = 0
  let i = 0
  for (const m of sql.matchAll(TOKEN)) {
    const at = m.index ?? 0
    if (at > last) out.push(sql.slice(last, at))
    const [text, comment, str, num, word] = m
    if (comment) out.push(<span key={i++} className="cm">{text}</span>)
    else if (str) out.push(<span key={i++} className="str">{text}</span>)
    else if (num) out.push(<span key={i++} className="num">{text}</span>)
    else if (word && KEYWORDS.has(word.toUpperCase())) out.push(<span key={i++} className="kw">{text}</span>)
    else out.push(text)
    last = at + text.length
  }
  if (last < sql.length) out.push(sql.slice(last))
  return out
}

/** Light formatting for one-line SQL: break before major clauses. */
export function prettySql(sql: string): string {
  if (sql.includes('\n')) return sql
  return sql.replace(/\s+(FROM|WHERE|GROUP BY|HAVING|ORDER BY|LIMIT|JOIN|LEFT JOIN)\s/gi, (_m, k) => `\n${k.toUpperCase()} `)
}
