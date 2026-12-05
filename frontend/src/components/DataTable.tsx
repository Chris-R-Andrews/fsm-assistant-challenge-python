import type { ReactNode } from 'react'
import type { Cell } from '../api/types'
import { fmtCell } from '../lib/format'

/** Plain results table: mono figures, right-aligned numbers, header rule in ink. */
export function DataTable({
  columns,
  rows,
  caption,
  renderCell,
}: {
  columns: string[]
  rows: Cell[][]
  caption?: ReactNode
  renderCell?: (value: Cell, column: string) => ReactNode | undefined
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        {caption && <caption className="pb-2 text-left text-[13px] text-ink2">{caption}</caption>}
        <thead>
          <tr className="border-b border-ink">
            {columns.map((c, i) => (
              <th
                key={c + i}
                scope="col"
                className={`px-3 py-2 font-semibold first:pl-0 last:pr-0 ${
                  rows.length > 0 && typeof rows[0][i] === 'number' ? 'text-right' : 'text-left'
                }`}
              >
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="font-mono text-[13px]">
          {rows.map((r, ri) => (
            <tr key={ri} className="border-b border-rule">
              {r.map((v, ci) => (
                <td
                  key={ci}
                  className={`px-3 py-2 first:pl-0 last:pr-0 ${typeof v === 'number' ? 'text-right' : 'text-left'}`}
                >
                  {renderCell?.(v, columns[ci]) ?? fmtCell(v, columns[ci])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
