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

type BuzzRow = { date: string; buzz: number };
type PriceRow = { date: string; close: number };

export function OverlayChart({ title, buzz, price }: { title: string; buzz: BuzzRow[]; price: PriceRow[] }) {
  const labels = Array.from(new Set([...buzz.map((r) => r.date), ...price.map((p) => p.date)])).sort();
  const buzzMap = new Map(buzz.map((r) => [r.date, r.buzz]));
  const priceMap = new Map(price.map((r) => [r.date, r.close]));
  const data = {
    labels,
    datasets: [
      {
        label: "Buzz",
        data: labels.map((d) => buzzMap.get(d) ?? null),
        borderColor: "#60a5fa",
        yAxisID: "y",
        tension: 0.25,
      },
      {
        label: "Price",
        data: labels.map((d) => priceMap.get(d) ?? null),
        borderColor: "#f59e0b",
        yAxisID: "y1",
        tension: 0.25,
      },
    ],
  };
  const options = {
    animation: false,
    plugins: { legend: { position: "bottom" as const, labels: { color: "#cbd5e1" } } },
    scales: {
      x: { ticks: { color: "#9aa4b2" }, grid: { color: "#1f2937" } },
      y: { position: "left" as const, ticks: { color: "#9aa4b2" }, grid: { color: "#1f2937" } },
      y1: { position: "right" as const, ticks: { color: "#9aa4b2" }, grid: { drawOnChartArea: false } },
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

