type KpiProps = { label: string; value: string | number };

export function Kpi({ label, value }: KpiProps) {
  return (
    <div className="card p-4">
      <div className="muted text-xs uppercase tracking-wide">{label}</div>
      <div className="mt-2 text-2xl font-semibold">{value}</div>
    </div>
  );
}

