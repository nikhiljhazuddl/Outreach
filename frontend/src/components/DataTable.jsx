import clsx from 'clsx'

export default function DataTable({ columns, rows, onRowClick, empty = 'No data' }) {
  if (!rows?.length) {
    return <div className="card text-center text-sm text-zuddl-gray py-10">{empty}</div>
  }
  return (
    <div className="card !p-0 overflow-hidden">
      <table className="w-full text-sm">
        <thead className="bg-zuddl-light">
          <tr>
            {columns.map((c) => (
              <th
                key={c.key}
                className="text-left font-heading font-semibold text-xs uppercase tracking-wide text-zuddl-gray px-4 py-3"
              >
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr
              key={row.id ?? i}
              onClick={() => onRowClick?.(row)}
              className={clsx(
                'border-t border-zuddl-border',
                onRowClick && 'cursor-pointer hover:bg-zuddl-light/60',
              )}
            >
              {columns.map((c) => (
                <td key={c.key} className="px-4 py-3 text-[#101828]">
                  {c.render ? c.render(row) : row[c.key]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
