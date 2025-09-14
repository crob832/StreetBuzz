export type AnalyzePayload = {
  subs: string[];
  lookback: number;
  prefer_finbert: boolean;
  min_posts: number;
  comment_w: number;
  sent_w: number;
  extra_dic: string;
  include_comments?: boolean;
  include_news?: boolean;
  news_feeds?: string[];
};

export async function analyzeAPI(payload: AnalyzePayload, baseUrl = API_BASE) {
  // Client-side timeout safeguard to avoid indefinite UI hangs
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 60_000); // 60s
  const res = await fetch(`${baseUrl}/analyze`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: ctl.signal,
  }).finally(() => clearTimeout(t));
  if (!res.ok) {
    throw new Error(`API error ${res.status}`);
  }
  return res.json();
}

export async function screenerAPI(params: {
  kind?: "ticker" | "topic";
  days?: number;
  min_posts?: number;
  min_buzz?: number;
  min_change?: number;
}, baseUrl = API_BASE) {
  const u = new URL(`${baseUrl}/screener`);
  if (params.kind) u.searchParams.set("kind", params.kind);
  if (params.days != null) u.searchParams.set("days", String(params.days));
  if (params.min_posts != null) u.searchParams.set("min_posts", String(params.min_posts));
  if (params.min_buzz != null) u.searchParams.set("min_buzz", String(params.min_buzz));
  if (params.min_change != null) u.searchParams.set("min_change", String(params.min_change));
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 30_000); // 30s
  const res = await fetch(u.toString(), { signal: ctl.signal }).finally(() => clearTimeout(t));
  if (!res.ok) throw new Error(`API error ${res.status}`);
  return res.json();
}

export async function priceAPI(ticker: string, days = 60, baseUrl = API_BASE) {
  const u = new URL(`${baseUrl}/price/${encodeURIComponent(ticker)}`);
  u.searchParams.set("days", String(days));
  const ctl = new AbortController();
  const t = setTimeout(() => ctl.abort(), 30_000); // 30s
  const res = await fetch(u.toString(), { signal: ctl.signal }).finally(() => clearTimeout(t));
  if (!res.ok) throw new Error(`API error ${res.status}`);
  return res.json();
}
const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";
