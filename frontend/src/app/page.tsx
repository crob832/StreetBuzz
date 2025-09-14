"use client";
import { useMemo, useState, useEffect } from "react";
import { analyzeAPI, screenerAPI, priceAPI } from "../lib/api";
import { Kpi } from "../components/Kpi";
import { DataTable } from "../components/DataTable";
import { LineChart } from "../components/LineChart";
import { Modal } from "../components/Modal";
import { OverlayChart } from "../components/OverlayChart";

const DEFAULT_SUBS = "stocks,investing,wallstreetbets,StockMarket,ETFs,options,personalfinance";
const DEFAULT_EXTRA = `AAPL|Apple|apple|$AAPL
MSFT|Microsoft|microsoft|$MSFT
NVDA|NVIDIA|nvidia|$NVDA
AMZN|Amazon|amazon|$AMZN
GOOGL|Alphabet|google|$GOOGL|GOOG|$GOOG
META|Meta Platforms|facebook|fb|$META
TSLA|Tesla|tesla|$TSLA
SPY|SPDR S&P 500 ETF|spy|$SPY
QQQ|Invesco QQQ|qqq|$QQQ
VTI|Vanguard Total Stock Market ETF|vti|$VTI`;

export default function Page() {
  const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://localhost:8000";
  const [subs, setSubs] = useState(DEFAULT_SUBS);
  const [lookback, setLookback] = useState(14);
  const [minPosts, setMinPosts] = useState(3);
  const [commentW, setCommentW] = useState(0.5);
  const [sentW, setSentW] = useState(0.2);
  const [preferFinbert, setPreferFinbert] = useState(true);
  const [extra, setExtra] = useState(DEFAULT_EXTRA);
  const [includeComments, setIncludeComments] = useState(false);
  const [includeNews, setIncludeNews] = useState(false);
  const [newsFeeds, setNewsFeeds] = useState<string>(
    [
      "https://www.cnbc.com/id/100003114/device/rss/rss.html",
      "https://www.nasdaq.com/feed/rssoutbound",
      "https://feeds.a.dj.com/rss/RSSMarketsMain.xml"
    ].join("\n")
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<any | null>(null);
  const [range, setRange] = useState<7 | 14 | 30>(7);
  const [watchlist, setWatchlist] = useState<string[]>([]);
  const [focus, setFocus] = useState<string>("");
  const [priceRows, setPriceRows] = useState<{date:string; close:number}[] | null>(null);
  const [priceErr, setPriceErr] = useState<string | null>(null);

  // screener state
  const [scrKind, setScrKind] = useState<"ticker" | "topic">("ticker");
  const [scrDays, setScrDays] = useState(7);
  const [scrMinPosts, setScrMinPosts] = useState(3);
  const [scrMinBuzz, setScrMinBuzz] = useState(0);
  const [scrMinChange, setScrMinChange] = useState(0.5);
  const [scrLoading, setScrLoading] = useState(false);
  const [scrRows, setScrRows] = useState<any[]>([]);

  const onAnalyze = async () => {
    setLoading(true);
    setError(null);
    try {
      const payload = {
        subs: subs.split(",").map((s) => s.trim()).filter(Boolean),
        lookback,
        prefer_finbert: preferFinbert,
        min_posts: minPosts,
        comment_w: commentW,
        sent_w: sentW,
        extra_dic: extra,
        include_comments: includeComments,
        include_news: includeNews,
        news_feeds: includeNews ? newsFeeds.split(/\r?\n/).map(s=>s.trim()).filter(Boolean) : undefined,
      };
      const res = await analyzeAPI(payload);
      setData(res);
    } catch (e: any) {
      setError(e.message || "Failed to analyze");
    } finally {
      setLoading(false);
    }
  };

  const kpis = data?.kpis || { posts: 0, withTickers: 0, withTopics: 0, subsCount: 0, windowDays: lookback };

  const topTickers = data?.topTickers || [];
  const topTopics = data?.topTopics || [];
  const tickerSeries = data?.tickerSeries || [];
  const topicSeries = data?.topicSeries || [];
  const tickerMovers = data?.tickerMovers || [];
  const topicMovers = data?.topicMovers || [];
  const explanations = data?.explanations || {};
  const [explainTarget, setExplainTarget] = useState<string | null>(null);
  const explain = explainTarget ? explanations?.[explainTarget] : null;

  const addToWatchlist = (t: string) => {
    if (!t) return;
    const next = Array.from(new Set([...(watchlist || []), t]));
    setWatchlist(next);
    if (typeof window !== "undefined") localStorage.setItem("watchlist", JSON.stringify(next));
  };
  const removeFromWatchlist = (t: string) => {
    const next = (watchlist || []).filter((x) => x !== t);
    setWatchlist(next);
    if (typeof window !== "undefined") localStorage.setItem("watchlist", JSON.stringify(next));
    if (focus === t) setFocus("");
  };

  const filteredTickerSeries = useMemo(() => {
    // keep last N days only
    if (!tickerSeries?.length) return [];
    // Dates are ISO strings; we’ll slice by last N distinct dates
    const dates = Array.from(new Set(tickerSeries.map((r: any) => r.date))).sort();
    const keep = new Set(dates.slice(-range));
    return tickerSeries.filter((r: any) => keep.has(r.date));
  }, [tickerSeries, range]);
  const filteredTopicSeries = useMemo(() => {
    if (!topicSeries?.length) return [];
    const dates = Array.from(new Set(topicSeries.map((r: any) => r.date))).sort();
    const keep = new Set(dates.slice(-range));
    return topicSeries.filter((r: any) => keep.has(r.date));
  }, [topicSeries, range]);

  // Load watchlist on mount (avoid SSR hydration mismatch)
  useEffect(() => {
    try {
      const saved = localStorage.getItem("watchlist");
      if (saved) setWatchlist(JSON.parse(saved));
    } catch {}
  }, []);

  // Derived after filtered series exist
  const buzzForFocus = useMemo(()=>{
    return filteredTickerSeries.filter((r:any)=>r.key===focus).map((r:any)=>({date:r.date, buzz:r.buzz}));
  }, [filteredTickerSeries, focus]);
  const priceBuzzCorr = useMemo(()=>{
    if (!priceRows || !buzzForFocus || buzzForFocus.length===0) return null as null | number;
    const mapBuzz = new Map(buzzForFocus.map((r: {date: string; buzz: number})=>[r.date, r.buzz] as const));
    const pr = priceRows as {date:string; close:number}[];
    const dates = pr.map((r: {date:string; close:number})=>r.date).filter((d: string)=>mapBuzz.has(d));
    if (dates.length < 5) return null;
    const x = dates.map(d=>mapBuzz.get(d) as number);
    const y = dates.map(d=>pr.find((row: {date:string; close:number})=>row.date===d)!.close);
    const zn = (arr:number[])=>{
      const m = arr.reduce((a,b)=>a+b,0)/arr.length;
      const v = Math.sqrt(arr.reduce((a,b)=>a+(b-m)*(b-m),0)/(arr.length||1));
      return arr.map(a=> v? (a-m)/v : 0);
    };
    const zx = zn(x), zy = zn(y);
    const num = zx.reduce((s,xi,i)=>s+xi*zy[i],0);
    const den = zx.length;
    return den? num/den : null;
  }, [priceRows, buzzForFocus]);

  const loadScreener = async () => {
    try {
      setScrLoading(true);
      const res = await screenerAPI({ kind: scrKind, days: scrDays, min_posts: scrMinPosts, min_buzz: scrMinBuzz, min_change: scrMinChange });
      setScrRows(res.rows || []);
    } catch (e: any) {
      setScrRows([]);
    } finally {
      setScrLoading(false);
    }
  };

  const fetchPrice = async () => {
    if (!focus) return;
    try {
      setPriceErr(null);
      const res = await priceAPI(focus, 90);
      setPriceRows(res.rows || []);
    } catch (e: any) {
      setPriceErr(e.message || "Price API failed");
      setPriceRows(null);
    }
  };

  return (
    <div className="space-y-6">
      {/* Controls */}
      <section className="card p-4">
        <h2 className="text-lg font-medium">Settings</h2>
        <div className="mt-3 grid md:grid-cols-2 gap-4">
          <div>
            <label className="muted text-sm">Subreddits (comma-sep)</label>
            <input value={subs} onChange={(e) => setSubs(e.target.value)} className="mt-1 w-full bg-transparent border border-white/10 rounded px-3 py-2" />
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div>
              <label className="muted text-sm">Lookback (days)</label>
              <input type="number" min={7} max={30} value={lookback} onChange={(e) => setLookback(parseInt(e.target.value || "14"))} className="mt-1 w-full bg-transparent border border-white/10 rounded px-3 py-2" />
            </div>
            <div>
              <label className="muted text-sm">Min posts</label>
              <input type="number" min={1} max={10} value={minPosts} onChange={(e) => setMinPosts(parseInt(e.target.value || "3"))} className="mt-1 w-full bg-transparent border border-white/10 rounded px-3 py-2" />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-4">
            <div>
              <label className="muted text-sm">Comment weight</label>
              <input type="number" step="0.1" min={0} max={2} value={commentW} onChange={(e) => setCommentW(parseFloat(e.target.value || "0.5"))} className="mt-1 w-full bg-transparent border border-white/10 rounded px-3 py-2" />
            </div>
            <div>
              <label className="muted text-sm">Sentiment weight</label>
              <input type="number" step="0.05" min={0} max={0.5} value={sentW} onChange={(e) => setSentW(parseFloat(e.target.value || "0.2"))} className="mt-1 w-full bg-transparent border border-white/10 rounded px-3 py-2" />
            </div>
            <div className="flex items-end">
              <label className="inline-flex items-center gap-2">
                <input type="checkbox" checked={preferFinbert} onChange={(e) => setPreferFinbert(e.target.checked)} />
                <span className="muted">Prefer FinBERT</span>
              </label>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-4">
            <div className="flex items-end">
              <label className="inline-flex items-center gap-2">
                <input type="checkbox" checked={includeComments} onChange={(e)=>setIncludeComments(e.target.checked)} />
                <span className="muted">Include top comments (slower)</span>
              </label>
            </div>
            <div className="flex items-end">
              <label className="inline-flex items-center gap-2">
                <input type="checkbox" checked={includeNews} onChange={(e)=>setIncludeNews(e.target.checked)} />
                <span className="muted">Include news RSS</span>
              </label>
            </div>
            {includeNews && (
              <div className="md:col-span-2">
                <label className="muted text-sm">News RSS feeds (one per line)</label>
                <textarea value={newsFeeds} onChange={(e)=>setNewsFeeds(e.target.value)} rows={4} className="mt-1 w-full bg-transparent border border-white/10 rounded px-3 py-2"></textarea>
              </div>
            )}
          </div>
          <div className="md:col-span-2">
            <label className="muted text-sm">Extra tickers (TICKER|Name|alias… per line)</label>
            <textarea value={extra} onChange={(e) => setExtra(e.target.value)} rows={6} className="mt-1 w-full bg-transparent border border-white/10 rounded px-3 py-2"></textarea>
          </div>
        </div>
        <div className="mt-4">
          <button onClick={onAnalyze} disabled={loading} className="px-4 py-2 bg-blue-600 hover:bg-blue-500 rounded disabled:opacity-60">
            {loading ? "Fetching…" : "Fetch & Analyze"}
          </button>
          {error && <span className="text-red-400 ml-3">{error}</span>}
        </div>
      </section>

      {/* KPIs */}
      <section className="grid grid-cols-2 md:grid-cols-5 gap-4">
        <Kpi label="Posts" value={kpis.posts} />
        <Kpi label="With tickers" value={kpis.withTickers} />
        <Kpi label="With topics" value={kpis.withTopics} />
        <Kpi label="Subs" value={kpis.subsCount} />
        <Kpi label="Window (days)" value={kpis.windowDays} />
      </section>

      {/* Top Movers */}
      <section className="grid md:grid-cols-2 gap-4">
        <DataTable
          title="Top Ticker Movers (Δ Buzz vs prev 3d)"
          rows={tickerMovers.slice(0, 8)}
          cols={[
            { key: "key", header: "Ticker", format: (v) => (
              <div className="flex items-center gap-2">
                <button className="px-2 py-0.5 bg-blue-600/60 rounded text-xs" onClick={() => addToWatchlist(v as string)}>+ Watch</button>
                <button className="px-2 py-0.5 bg-white/10 rounded text-xs" onClick={() => setExplainTarget(v as string)}>Explain</button>
                <span>{String(v)}</span>
              </div>
            ) },
            { key: "last", header: "Last", format: (v) => Number(v).toFixed(2) },
            { key: "prev", header: "Prev", format: (v) => Number(v).toFixed(2) },
            { key: "change", header: "Δ", format: (v) => <span className={Number(v) >= 0 ? "text-green-400" : "text-red-400"}>{Number(v).toFixed(2)}</span> },
          ]}
        />
        <DataTable
          title="Top Topic Movers (Δ Buzz vs prev 3d)"
          rows={topicMovers.slice(0, 8)}
          cols={[
            { key: "key", header: "Topic" },
            { key: "last", header: "Last", format: (v) => Number(v).toFixed(2) },
            { key: "prev", header: "Prev", format: (v) => Number(v).toFixed(2) },
            { key: "change", header: "Δ", format: (v) => <span className={Number(v) >= 0 ? "text-green-400" : "text-red-400"}>{Number(v).toFixed(2)}</span> },
          ]}
        />
      </section>

      {/* Tables */}
      <section className="grid md:grid-cols-2 gap-4">
        <DataTable
          title="Top Tickers (last ~7d)"
          rows={topTickers}
          cols={[
            { key: "tickers" as any, header: "Ticker", format: (v, row: any) => (
              <div className="flex items-center gap-2">
                <button className="px-2 py-0.5 bg-blue-600/60 rounded text-xs" onClick={() => addToWatchlist(row.tickers)}>
                  + Watch
                </button>
                <span>{row.tickers}</span>
              </div>
            ) },
            { key: "Buzz" as any, header: "Buzz", format: (v, row: any) => (
              <span>
                {Number(v).toFixed(2)}
                {Number(v) > 1.5 && Number(row.Posts) >= minPosts && (
                  <span className="ml-2 text-xs px-1.5 py-0.5 rounded bg-yellow-500/20 text-yellow-300">ALERT</span>
                )}
              </span>
            ) },
            { key: "AvgSent" as any, header: "Avg Sent", format: (v) => Number(v).toFixed(2) },
            { key: "Posts" as any, header: "Posts" },
          ]}
        />
        <DataTable
          title="Top Topics (last ~7d)"
          rows={topTopics}
          cols={[
            { key: "topics" as any, header: "Topic" },
            { key: "Buzz" as any, header: "Buzz", format: (v) => Number(v).toFixed(2) },
            { key: "AvgSent" as any, header: "Avg Sent", format: (v) => Number(v).toFixed(2) },
            { key: "Posts" as any, header: "Posts" },
          ]}
        />
      </section>

      {/* Screener */}
      <section className="card p-4">
        <div className="flex items-center justify-between">
          <h3 className="text-lg font-medium">Screener</h3>
          <div className="flex items-center gap-2">
            <label className="muted text-sm">Kind</label>
            <select value={scrKind} onChange={(e)=>setScrKind(e.target.value as any)} className="bg-transparent border border-white/10 rounded px-2 py-1">
              <option value="ticker">Ticker</option>
              <option value="topic">Topic</option>
            </select>
            <label className="muted text-sm">Days</label>
            <input type="number" min={3} max={30} value={scrDays} onChange={(e)=>setScrDays(parseInt(e.target.value||"7"))} className="w-20 bg-transparent border border-white/10 rounded px-2 py-1" />
            <label className="muted text-sm">Min posts</label>
            <input type="number" min={1} max={50} value={scrMinPosts} onChange={(e)=>setScrMinPosts(parseInt(e.target.value||"3"))} className="w-20 bg-transparent border border-white/10 rounded px-2 py-1" />
            <label className="muted text-sm">Min Buzz</label>
            <input type="number" step="0.1" value={scrMinBuzz} onChange={(e)=>setScrMinBuzz(parseFloat(e.target.value||"0"))} className="w-24 bg-transparent border border-white/10 rounded px-2 py-1" />
            <label className="muted text-sm">Min Δ</label>
            <input type="number" step="0.1" value={scrMinChange} onChange={(e)=>setScrMinChange(parseFloat(e.target.value||"0.5"))} className="w-24 bg-transparent border border-white/10 rounded px-2 py-1" />
            <button onClick={loadScreener} className="px-3 py-1 bg-blue-600 rounded disabled:opacity-60" disabled={scrLoading}>{scrLoading?"Loading…":"Run"}</button>
            <a className="px-3 py-1 bg-white/10 rounded" href={`${API_BASE}/export/${scrKind==='ticker'?'daily_ticker':'daily_topic'}.csv?days=${scrDays}`} target="_blank">Export CSV</a>
          </div>
        </div>
        <div className="mt-3">
          <DataTable
            title="Results"
            rows={scrRows}
            cols={[
              { key: "key", header: scrKind === 'ticker' ? "Ticker" : "Topic" },
              { key: "last", header: "Last", format: (v)=> Number(v).toFixed(2) },
              { key: "prev", header: "Prev", format: (v)=> Number(v).toFixed(2) },
              { key: "change", header: "Δ", format: (v)=> <span className={Number(v)>=0?"text-green-400":"text-red-400"}>{Number(v).toFixed(2)}</span> },
              { key: "postsWindow", header: "Posts" },
            ]}
          />
        </div>
      </section>

      {/* Charts */}
      <section className="space-y-3">
        <div className="flex items-center gap-2">
          <span className="muted text-sm">Range:</span>
          {[7, 14, 30].map((r) => (
            <button key={r} onClick={() => setRange(r as any)} className={`px-2 py-1 rounded border ${range===r?"bg-white/10 border-white/20":"border-white/10"}`}>{r}d</button>
          ))}
        </div>
        <div className="grid md:grid-cols-2 gap-4">
          <LineChart title={`Ticker Buzz (last ~${range}d)`} series={filteredTickerSeries} />
          <LineChart title={`Topic Buzz (last ~${range}d)`} series={filteredTopicSeries} />
        </div>
      </section>

      {/* Watchlist + Focus */}
      <section className="grid md:grid-cols-3 gap-4">
        <div className="card p-4 md:col-span-1">
          <h3 className="text-lg font-medium">Watchlist</h3>
          <div className="mt-2 space-y-2">
            {(watchlist || []).length === 0 && <div className="muted text-sm">Use + Watch on top tickers</div>}
            {(watchlist || []).map((t) => (
              <div key={t} className={`flex items-center justify-between bg-white/5 rounded px-2 py-1 ${focus===t?"ring-2 ring-blue-500":""}`}>
                <button onClick={() => setFocus(t)} className="text-left">{t}</button>
                <button onClick={() => removeFromWatchlist(t)} className="text-red-300 text-xs">Remove</button>
              </div>
            ))}
          </div>
        </div>
        <div className="md:col-span-2 space-y-3">
          <div className="card p-4">
            <h3 className="text-lg font-medium">Focus {focus ? `— ${focus}` : "(pick a watchlist ticker)"}</h3>
            {focus && (
              <div className="mt-3 grid md:grid-cols-3 gap-4">
                <a className="muted underline" href={`https://finance.yahoo.com/quote/${focus}`} target="_blank">Yahoo Finance</a>
                <a className="muted underline" href={`https://www.tradingview.com/symbols/${focus}`} target="_blank">TradingView</a>
                <a className="muted underline" href={`https://www.reddit.com/search/?q=${encodeURIComponent(focus)}&type=link`} target="_blank">Reddit Search</a>
              </div>
          )}
        </div>
          {focus && (
            <LineChart title={`Buzz — ${focus}`} series={filteredTickerSeries.filter((r:any)=>r.key===focus)} />
          )}
          {focus && (
            <div className="card p-4">
              <div className="flex items-center gap-2">
                <button className="px-3 py-1 bg-blue-600 rounded" onClick={fetchPrice}>Fetch price</button>
                {priceErr && <span className="text-red-400">{priceErr}</span>}
                {priceRows && priceRows.length>0 && (
                  <span className="muted text-sm">Loaded {priceRows.length} price rows</span>
                )}
              </div>
              {priceRows && priceRows.length>0 && (
                <div className="mt-3">
                  {priceBuzzCorr!=null && (
                    <div className="muted text-sm mb-2">Buzz–Price correlation: {priceBuzzCorr.toFixed(2)}</div>
                  )}
                  <OverlayChart
                    title={`Buzz vs Price — ${focus}`}
                    buzz={buzzForFocus}
                    price={priceRows}
                  />
                </div>
              )}
            </div>
          )}
          {focus && (
            <PriceLoader focus={focus} series={filteredTickerSeries.filter((r:any)=>r.key===focus).map((r:any)=>({date:r.date,buzz:r.buzz}))} />
          )}
          {focus && (
            <DataTable
              title={`Recent posts — ${focus}`}
              rows={(data?.posts||[]).filter((p:any)=>Array.isArray(p.tickers) && p.tickers.includes(focus)).slice(0,15)}
              cols={[
                { key: "date", header: "Date" },
                { key: "subreddit", header: "Sub" },
                { key: "title", header: "Title", format: (v, row:any) => <a className="underline" href={row.link} target="_blank">{row.title}</a> },
              ]}
            />
          )}
        </div>
      </section>

      {/* Explain Modal */}
      <Modal open={!!explainTarget} onClose={() => setExplainTarget(null)}>
        {explain ? (
          <div className="space-y-3">
            <h3 className="text-xl font-semibold">Why trending — {explain.key}</h3>
            <p className="muted">{explain.summary}</p>
            {Array.isArray(explain.keywords) && explain.keywords.length > 0 && (
              <div>
                <div className="muted text-sm mb-1">Top keywords</div>
                <div className="flex flex-wrap gap-2">
                  {explain.keywords.map((k: any, i: number) => (
                    <span key={i} className="px-2 py-1 bg-white/10 rounded text-sm">{k[0]} <span className="muted">({k[1]})</span></span>
                  ))}
                </div>
              </div>
            )}
            {Array.isArray(explain.samplePosts) && explain.samplePosts.length > 0 && (
              <div>
                <div className="muted text-sm mb-1">Recent posts</div>
                <ul className="space-y-1">
                  {explain.samplePosts.map((p: any, i: number) => (
                    <li key={i}>
                      <a className="underline" href={p.link} target="_blank">[{p.date}] r/{p.subreddit} — {p.title}</a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <div className="muted">No explanation available.</div>
        )}
      </Modal>
    </div>
  );
}

function parseSimpleCSV(input: string): { date: string; close: number }[] {
  const lines = input.split(/\r?\n/).filter(Boolean);
  // try to detect header
  const isHeader = /date/i.test(lines[0]) && /(close|price)/i.test(lines[0]);
  const rows = (isHeader ? lines.slice(1) : lines).map((ln) => ln.split(/,|\t/));
  const out: { date: string; close: number }[] = [];
  for (const r of rows) {
    if (r.length < 2) continue;
    const date = r[0].trim();
    const close = parseFloat(r[1]);
    if (!date || isNaN(close)) continue;
    out.push({ date, close });
  }
  return out;
}

function PriceLoader({ focus, series }: { focus: string; series: { date: string; buzz: number }[] }) {
  const [raw, setRaw] = useState("");
  const [price, setPrice] = useState<{ date: string; close: number }[] | null>(null);
  const onLoad = () => {
    const parsed = parseSimpleCSV(raw);
    setPrice(parsed);
  };
  return (
    <div className="card p-4">
      <h3 className="text-lg font-medium">Overlay price — {focus}</h3>
      <p className="muted text-sm">Paste CSV with columns: date,close (YYYY-MM-DD, numeric)</p>
      <textarea value={raw} onChange={(e)=>setRaw(e.target.value)} rows={6} className="mt-2 w-full bg-transparent border border-white/10 rounded px-3 py-2" placeholder={`date,close\n2025-01-01,250.12`} />
      <div className="mt-2">
        <button className="px-3 py-1 bg-blue-600 rounded" onClick={onLoad}>Load</button>
      </div>
      {price && (
        <div className="mt-4">
          <OverlayChart title={`Buzz vs Price — ${focus}`} buzz={series} price={price} />
        </div>
      )}
    </div>
  );
}
