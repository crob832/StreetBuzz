US Retail Investor Pulse — Migration Notes

What’s included
- FastAPI backend exposing your analysis via /analyze
- Core Python module with fetching, tagging, sentiment, and buzz logic
- Next.js + Tailwind frontend (app router) to interact with the API
 - v2 additions: SQLite persistence, periodic warm job, screener and price endpoints

Backend (FastAPI)
- Location: api/main.py (app), core/analysis.py (logic)
- Install: python -m venv .venv && .venv/Scripts/activate (Windows) or source .venv/bin/activate (Unix)
- pip install -r requirements.txt
- Run: uvicorn api.main:app --reload --port 8000
- Test: GET http://localhost:8000/health
- Env (optional):
  - PULSE_DB_PATH=./data/pulse.db (SQLite file location)
  - PULSE_SCHEDULER=true|false (enable/disable periodic warm job)
  - PULSE_SYMBOLS_CSV=./data/us_symbols.csv (CSV with columns: ticker,name,aliases)

Frontend (Next.js)
- Location: frontend/
- Install: cd frontend && npm install
- Dev: npm run dev (served at http://localhost:3000)
- The app calls the FastAPI backend at http://localhost:8000/analyze

API contract
- POST /analyze with JSON body:
  {
    "subs": ["stocks", "investing"], "lookback": 14,
    "prefer_finbert": true, "min_posts": 3,
    "comment_w": 0.5, "sent_w": 0.2,
    "extra_dic": "AAPL|Apple|apple|$AAPL\n...",
    "include_comments": false,
    "include_news": false,
    "news_feeds": ["https://www.cnbc.com/id/100003114/device/rss/rss.html", "https://www.nasdaq.com/feed/rssoutbound"]
  }
- Response fields: posts, topTickers, topTopics, tickerSeries, topicSeries, kpis

- GET /screener?kind=ticker|topic&days=7&min_posts=3&min_buzz=0&min_change=0.5
  - Returns { rows: [{ key, last, prev, change, postsWindow }] }

- GET /price/{ticker}?days=60
  - Returns { rows: [{ date, close }] } (requires yfinance)

- GET /export/daily_ticker.csv?days=7 (or daily_topic.csv)
  - CSV export of recent daily aggregates

Notes
- Sentiment prefers FinBERT if transformers/torch are installed; otherwise falls back to VADER (if available), else zeros.
- Reddit is accessed via public JSON/RSS with a custom User-Agent; no API keys required.
- You can keep using the original Streamlit app in app_nz_finance_pulse.py; it’s unchanged and now US-focused.
- A background task runs every ~6 hours (if enabled) to pre-warm data into SQLite for the screener.
 - Entity map includes cashtags automatically; common ambiguous tickers (e.g., CAT, IT) are guarded to reduce false positives.
 - Optional subreddit-specific ignore filters applied to tickers (e.g., personalfinance).
