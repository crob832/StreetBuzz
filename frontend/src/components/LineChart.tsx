"use client";
import { Line } from "react-chartjs-2";
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
} from "chart.js";

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend);

type SeriesRow = { key: string; date: string; buzz: number };

export function LineChart({ title, series }: { title: string; series: SeriesRow[] }) {
  // group by key
  const byKey: Record<string, SeriesRow[]> = {};
  for (const r of series) {
    (byKey[r.key] ||= []).push(r);
  }
  const keys = Object.keys(byKey);

  const labels = Array.from(
    new Set(series.map((r) => r.date)).values()
  ).sort();

  const colors = [
    "#60a5fa",
    "#34d399",
    "#f472b6",
    "#f59e0b",
    "#a78bfa",
    "#22d3ee",
    "#fb7185",
    "#84cc16",
  ];

  const data = {
    labels,
    datasets: keys.slice(0, 8).map((k, i) => {
      const map = new Map(byKey[k].map((r) => [r.date, r.buzz]));
      return {
        label: k,
        data: labels.map((d) => map.get(d) ?? null),
        borderColor: colors[i % colors.length],
        backgroundColor: "transparent",
        tension: 0.25,
      } as const;
    }),
  };

  const options = {
    animation: false,
    plugins: {
      legend: { position: "bottom" as const, labels: { color: "#cbd5e1" } },
      tooltip: { enabled: true },
      title: { display: false },
    },
    scales: {
      x: { ticks: { color: "#9aa4b2" }, grid: { color: "#1f2937" } },
      y: { ticks: { color: "#9aa4b2" }, grid: { color: "#1f2937" } },
    },
    maintainAspectRatio: false,
  };

  return (
    <div className="card p-4">
      <h3 className="text-lg font-medium mb-2">{title}</h3>
      <div className="h-64">
        <Line data={data as any} options={options as any} />
      </div>
    </div>
  );
}

