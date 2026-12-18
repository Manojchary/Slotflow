import type { ReactNode } from 'react'

interface DataTableProps {
  label: string
  columns: string[]
  rows: { key: string; cells: ReactNode[] }[]
}

/** On narrow screens the table scrolls inside its frame, also with the keyboard. */
export function DataTable({ label, columns, rows }: DataTableProps) {
  return (
    <div className="table-frame" role="region" aria-label={label} tabIndex={0}>
      <table>
        <thead>
          <tr>
            {columns.map((column) => (
              <th key={column} scope="col">
                {column}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(({ key, cells }) => (
            <tr key={key}>
              {cells.map((cell, index) => (
                <td key={columns[index]}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
