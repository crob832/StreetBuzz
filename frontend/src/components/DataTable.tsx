type Col<T> = { key: keyof T | string; header: string; format?: (v: any, row?: T) => string | JSX.Element };

export function DataTable<T extends Record<string, any>>({
  rows,
  cols,
  title,
}: {
  rows: T[];
  cols: Col<T>[];
  title: string;
}) {
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between">
        <h3 className="text-lg font-medium">{title}</h3>
        <span className="muted text-sm">{rows.length} rows</span>
      </div>
      <div className="overflow-x-auto mt-3">
        <table className="min-w-full text-sm">
          <thead className="text-left muted">
            <tr>
              {cols.map((c) => (
                <th key={String(c.key)} className="py-2 pr-4 font-medium">
                  {c.header}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((r, i) => (
              <tr key={i} className="border-t border-white/10">
                {cols.map((c) => {
                  const val = (r as any)[c.key as any];
                  return (
                    <td key={String(c.key)} className="py-2 pr-4">
                      {c.format ? (c.format as any)(val, r) : String(val ?? "")}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
