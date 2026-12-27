export interface Bar {
  id: string;
  label: string;
  /** Only decides the length of the bar. */
  size: number;
  /** The exact figure, as text. */
  value: string;
  detail?: string;
}

/** Amounts to compare. Every bar shows its exact figure, so nothing depends on colour. */
export function Bars({ label, rows }: { label: string; rows: Bar[] }) {
  const largest = Math.max(...rows.map((row) => row.size), 0);
  return (
    <ul aria-label={label} className="space-y-3.5 p-5">
      {rows.map((row) => (
        <li key={row.id} className="text-sm">
          <div className="mb-1 flex justify-between gap-3">
            <span className="min-w-0 truncate">{row.label}</span>
            <span className="whitespace-nowrap tabular-nums">
              <span className="font-medium">{row.value}</span>
              {row.detail && <span className="text-muted"> · {row.detail}</span>}
            </span>
          </div>
          <div className="h-2" aria-hidden>
            <div
              className="h-full rounded-r bg-series-1"
              style={{ width: `${largest > 0 ? (Math.max(row.size, 0) / largest) * 100 : 0}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}
