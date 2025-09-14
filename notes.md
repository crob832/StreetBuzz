Project Notes — US Retail Investor Pulse

Overview
- Full‑stack app to track US retail investor chatter and topics via Reddit.
- Architecture:
  - Backend: FastAPI (`api/`) using analysis utilities in `core/analysis.py`.
  - Frontend: Next.js + Tailwind (`frontend/`) with charts, tables, screener, watchlist.
  - Optional Streamlit app: `app_nz_finance_pulse.py` (now US‑focused) for single‑file runs.
- Data sources: Reddit public JSON/RSS (no API keys), optional news/PR RSS feeds.
- Sentiment: FinBERT (if installed) with GPU support; VADER fallback; zero otherwise.

Key Features Implemented
- US market migration
  - Default US subreddits (stocks, investing, wallstreetbets, StockMarket, ETFs, options, personalfinance).
  - Topic keywords tuned for US (Retirement, Rates/Fed, Options, ETFs, etc.).
- Entity/tagging improvements
  - Robust ticker matcher: exact ticker, aliases, and cashtags (`$TICKER`), with better boundaries for `$AAPL`/`#NVDA`.
  - Ambiguity guard for common words (e.g., CAT, IT, LOVE); skip plain `\bTICKER\b` for ambiguous tickers.
  - Subreddit‑specific ignore sets (e.g., personalfinance) to curb false positives.
  - CSV symbol loader (`data/us_symbols.csv`) merged into matcher; extend with env `PULSE_SYMBOLS_CSV`.
- Sentiment & text
  - Analyze `title + first 600 chars of selftext` (improves detection vs title only).
  - Optional inclusion of top comments (score‑filtered) for enriched sentiment/tagging.
  - Dedup near‑duplicate posts via normalized title.
- Buzz metric
  - Per‑key daily aggregates, z‑scores on posts and engagement (score + weighted comments), plus sentiment weight.
  - Top Tickers/Topics (last ~7d), Movers (Δ vs prev 3d) computed on backend.
- Explanations
  - Simple keyword extraction + sample posts and a one‑line “why trending” summary for top tickers.
- Frontend UI additions
  - Settings panel: subreddits, lookback, min posts, weights, FinBERT toggle, extra tickers.
  - Toggles for “Include top comments” and “Include news RSS” with editable feed list.
  - KPIs, Top Tickers/Topics tables, Top Movers, range selector for charts (7/14/30 days).
  - Watchlist with focus view, quick links (Yahoo/TradingView/Reddit), per‑ticker buzz chart.
  - Price overlay: paste CSV or fetch via price API; show buzz‑price correlation.
- Screener + persistence
  - SQLite persistence (`core/db.py`) for posts + daily aggregates; env `PULSE_DB_PATH`.
  - Background warm job (~6h) populates DB at startup; env `PULSE_SCHEDULER`.
  - Screener endpoint computes current vs prev 3d change with filters.
  - CSV export endpoints for daily aggregates.
- Performance improvements
  - Parallel Reddit fetching via ThreadPool + requests.Session, shorter timeouts, no artificial sleeps.
  - FinBERT optimizations: cached singleton, batching + dedup, shorter max_length, FP16 on GPU.
  - VADER singleton cache.

Backend — How To Run (Windows, PowerShell)
1) Open PowerShell and go to project root:
   - `cd "D:\Cherish\CHERISH FILES\UNIVERSITY\STATS 399\Indiviual Project\NZ Finance"`
2) Create and activate a new venv (avoid locked `.venv`):
   - `py -3 -m venv .venv_api`
   - `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` (if scripts blocked)
   - `.\.venv_api\Scripts\Activate.ps1`
3) Install dependencies:
   - `python -m pip install -U pip`
   - `pip install -r requirements.txt`
   - Optional price API: `pip install yfinance`
   - GPU PyTorch (driver shows CUDA 12.3 → use cu121 wheels):
     - `pip install torch --index-url https://download.pytorch.org/whl/cu121`
     - `pip install transformers`
   - CPU‑only fallback if space is tight: `pip install torch --index-url https://download.pytorch.org/whl/cpu`
4) Run the server:
   - `uvicorn api.main:app --reload --port 8000`
5) Health check:
   - Open `http://localhost:8000/health` → `{ "ok": true }`

Useful env vars (optional)
- `PULSE_DB_PATH=./data/pulse.db` (SQLite store)
- `PULSE_SCHEDULER=true|false` (enable periodic warm job)
- `PULSE_SYMBOLS_CSV=./data/us_symbols.csv` (symbol list)
- `PULSE_HF_LOCAL_ONLY=1|0` (FinBERT local-only; default 1 to avoid long model downloads)
- `PULSE_FETCH_TIMEOUT=8` (seconds for HTTP timeouts to Reddit/news)
- `PULSE_RSS_MAX=2` (max RSS URLs tried per subreddit during fallback)
- `PULSE_DISABLE_RSS=true|false` (skip RSS fallback entirely)

Frontend — How To Run
1) Install and start dev server:
   - `cd frontend`
   - `npm install`
   - Optionally set API base (if API not on 8000): `set NEXT_PUBLIC_API_BASE=http://127.0.0.1:8010` (Command Prompt) or `$env:NEXT_PUBLIC_API_BASE="http://127.0.0.1:8010"` (PowerShell)
   - `npm run dev`
2) Open `http://localhost:3000` and click “Fetch & Analyze”.

API Overview
- `GET /health` → `{ ok: true }`
- `POST /analyze`
  Body: `{ subs, lookback, prefer_finbert, min_posts, comment_w, sent_w, extra_dic, include_comments?, include_news?, news_feeds? }`
  Returns: `posts, topTickers, topTopics, tickerSeries, topicSeries, tickerMovers, topicMovers, explanations, kpis`
- `GET /screener?kind=ticker|topic&days=7&min_posts=3&min_buzz=0&min_change=0.5`
  Returns: `{ rows: [{ key, last, prev, change, postsWindow }] }`
- `GET /price/{ticker}?days=60` (needs `yfinance`)
  Returns: `{ rows: [{ date, close }] }`
- `GET /export/daily_ticker.csv?days=7` (or `daily_topic.csv`)

Troubleshooting — Windows Quick Fixes
- Activation policy: `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`
- Relative path confusion: use `.\n+  .\.venv_api\Scripts\Activate.ps1` (NOT `..venv_api`)
- “Permission denied” creating venv:
  - Kill locks: `Get-Process python,uvicorn -ErrorAction SilentlyContinue | Stop-Process -Force`
  - Remove stale venv: `Remove-Item -Recurse -Force .\.venv` (or create a new name like `.venv_api`)
- GPU PyTorch wheel too large / no space:
  - Use CPU build: `pip install torch --index-url https://download.pytorch.org/whl/cpu`
  - Or redirect caches: set `TMP`, `TEMP`, `PIP_CACHE_DIR`, `HF_HOME`, `TRANSFORMERS_CACHE` to a larger drive.
- Frontend shows "Fetching…" for a long time:
  - The backend now avoids downloading FinBERT by default (`PULSE_HF_LOCAL_ONLY=1`).
  - If you want FinBERT and have it cached, keep it on; to allow downloads, set `PULSE_HF_LOCAL_ONLY=0`.
  - Client-side calls abort after 60s (analyze) / 30s (others) with a timeout error instead of hanging.
  - You can further reduce worst-case backend waits by setting `PULSE_FETCH_TIMEOUT=8`, `PULSE_RSS_MAX=1`, or disabling RSS fallback via `PULSE_DISABLE_RSS=true`.
- Hydration error in Next.js:
  - Avoid reading `localStorage` during initial render; the watchlist is loaded in `useEffect` (fixed).
- “React is not defined”:
  - Import hooks directly from `react` and use `useEffect` instead of `React.useEffect` (fixed).
- Backend CORS / wrong directory:
  - Run `uvicorn api.main:app --app-dir "<project-root>"` from anywhere.

Performance Notes
- Fetch time dominates; we now fetch JSON concurrently per subreddit and fall back to RSS concurrently only if needed.
- Sentiment path is cached: VADER and FinBERT load once. FinBERT runs in batches with dedup and shorter sequences; FP16 on GPU.
- For fastest runs, start with 2–3 subs and 7‑day lookback, “Include comments/news” unchecked.

Limitations and Next Steps
- Entity map and ignore lists can still miss/over‑tag edge cases — extend `data/us_symbols.csv` and `SUB_IGNORE` as needed.
- Topic buckets are keyword‑based — consider BERTopic/embeddings for emerging theme discovery.
- Screener currently draws from default subs — add profiles to persist per‑sub set results.
- Persistence uses SQLite — migrate to Postgres/Timescale or ClickHouse for scale.
- Alerts/digests and screener presets — add per‑user rules and saved views.

Known Issues (observed during dev)
- Windows venv lock errors when recreating in place; solved by new venv name (`.venv_api`) or killing stray processes.
- Next.js hydration mismatches if UI reads browser APIs before mount; addressed by deferring watchlist load.
- Large GPU wheels may fail with limited disk; CPU build works fine and parallel fetch keeps overall latency acceptable.

Credits
- Reddit content fetched via public JSON/RSS; be mindful of their rules and rate limiting.
- Sentiment model: ProsusAI/finbert (Transformers); fallback to NLTK VADER.

Deploy (GitHub → Render + Vercel)
- Push to GitHub:
  - `git init && git add . && git commit -m "init"`
  - Create an empty repo on GitHub (no README), then:
    - `git remote add origin https://github.com/<you>/<repo>.git`
    - `git branch -M main && git push -u origin main`
- Backend (Render):
  - Render auto-detects `render.yaml`. Click “New +” → “Blueprint” → pick this repo.
  - Accept the two services. For the API service, ensure env vars are set as in render.yaml.
  - After deploy, note the API URL (e.g., https://investor-pulse-api.onrender.com/health).
- Frontend (Vercel or Render):
  - Vercel: Import the repo, set project root to `frontend`, add env `NEXT_PUBLIC_API_BASE` → your API URL, deploy.
  - Or Render Node service (already in render.yaml), ensure `NEXT_PUBLIC_API_BASE` is your API URL. Use Node 18+ (set `engines.node` in `frontend/package.json` or `NODE_VERSION` env var). Render uses `next start` with `-H 0.0.0.0`.
  - Open the frontend URL and use “Fetch & Analyze”.
