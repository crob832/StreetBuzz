from typing import List, Optional

from fastapi import FastAPI, Query, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from core.analysis import analyze, SUBS_DEFAULT
from core.analysis import compute_buzz  # for scheduled persistence recompute
from core import analysis
from core import db as dbmod

import os
import asyncio

SCHEDULER_ENABLED = os.getenv("PULSE_SCHEDULER", "true").lower() in {"1", "true", "yes"}
DB_PATH = os.getenv("PULSE_DB_PATH")


class AnalyzeRequest(BaseModel):
    subs: Optional[List[str]] = None
    lookback: int = 14
    prefer_finbert: bool = True
    min_posts: int = 3
    comment_w: float = 0.5
    sent_w: float = 0.20
    extra_dic: str = ""
    include_comments: bool = False
    include_news: bool = False
    news_feeds: Optional[List[str]] = None


app = FastAPI(title="US Retail Investor Pulse API", version="1.0.0")

# Allow local dev UIs
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health():
    return {"ok": True}


@app.post("/analyze")
def post_analyze(req: AnalyzeRequest):
    subs = req.subs if req.subs else SUBS_DEFAULT
    result = analyze(
        subs=subs,
        lookback=req.lookback,
        prefer_finbert=req.prefer_finbert,
        min_posts=req.min_posts,
        comment_w=req.comment_w,
        sent_w=req.sent_w,
        extra_dic=req.extra_dic,
        include_comments=req.include_comments,
        include_news=req.include_news,
        news_feeds=req.news_feeds,
    )
    return result


# Optional: APScheduler-lite using asyncio tasks
async def _scheduled_job():
    try:
        # analyze
        res = analyze(
            subs=SUBS_DEFAULT,
            lookback=14,
            prefer_finbert=True,
            min_posts=1,
            comment_w=0.5,
            sent_w=0.2,
            extra_dic="",
        )
        # convert posts back to DataFrame and recompute aggregates with full metrics
        import pandas as pd

        posts = pd.DataFrame(res.get("posts", []))
        if not posts.empty:
            # posts already contain sent/tickers/topics fields
            # add placeholders for engagement components if missing
            tg, pg = compute_buzz(posts, comment_weight=0.5, sent_weight=0.2)
            dbmod.upsert_posts(posts, DB_PATH)
            if not tg.empty:
                dbmod.upsert_daily(tg, table="daily_ticker", key_col="tickers", db_path=DB_PATH)
            if not pg.empty:
                dbmod.upsert_daily(pg, table="daily_topic", key_col="topics", db_path=DB_PATH)
    except Exception:
        # best-effort; ignore errors in background job
        pass


@app.on_event("startup")
async def _startup():
    # init DB
    dbmod.init_db(DB_PATH)
    # schedule periodic warm if enabled
    if SCHEDULER_ENABLED:
        async def loop():
            # initial delay
            await asyncio.sleep(2)
            while True:
                await _scheduled_job()
                # every 6 hours
                await asyncio.sleep(6 * 60 * 60)

        asyncio.create_task(loop())


@app.get("/screener")
def screener(
    kind: str = Query("ticker", regex="^(ticker|topic)$"),
    days: int = 7,
    min_posts: int = 2,
    min_buzz: float = -10.0,
    min_change: float = 0.0,
):
    import pandas as pd

    table = "daily_ticker" if kind == "ticker" else "daily_topic"
    key = "ticker" if kind == "ticker" else "topic"
    df = dbmod.load_recent_daily(table, days=days, db_path=DB_PATH)
    if df.empty:
        # Fallback: compute on the fly from fresh fetch if DB not warmed yet
        try:
            posts = analysis.fetch_posts(analysis.SUBS_DEFAULT, lookback_days=days)
            if posts is None or posts.empty:
                return {"rows": []}
            body = posts["selftext"] if "selftext" in posts.columns else ""
            text = posts["title"].fillna("") + " " + pd.Series(body).fillna("").str.slice(0, 600)
            posts["sent"] = analysis.sentiment_scores(text.tolist(), prefer_finbert=True)
            pats = analysis.build_entity_patterns(list(analysis.US_ENTITIES))
            posts["tickers"] = text.apply(lambda t: analysis.tag_tickers(t, pats))
            posts["topics"] = text.apply(analysis.tag_topics)
            tg, pg = compute_buzz(posts, comment_weight=0.5, sent_weight=0.2)
            df = tg if kind == "ticker" else pg
            if df is None or df.empty:
                return {"rows": []}
        except Exception:
            return {"rows": []}
    # compute last vs prev 3d avg change
    df["date"] = pd.to_datetime(df["date"]).dt.date
    last_date = df["date"].max()
    prev_cut = pd.to_datetime(last_date) - pd.Timedelta(days=3)
    df_last = df[df["date"] == last_date]
    df_prev = df[(df["date"] < last_date) & (df["date"] >= prev_cut.date())]
    if df_last.empty:
        return {"rows": []}
    curr = df_last.groupby(key)["buzz"].mean().rename("last").reset_index()
    prev = df_prev.groupby(key)["buzz"].mean().rename("prev").reset_index()
    joined = curr.merge(prev, on=key, how="left").fillna({"prev": 0.0})
    # add total posts in window
    posts_sum = df.groupby(key)["posts"].sum().rename("postsWindow").reset_index()
    joined = joined.merge(posts_sum, on=key, how="left")
    joined["change"] = joined["last"] - joined["prev"]
    # filter
    out = joined[(joined["postsWindow"] >= min_posts) & (joined["last"] >= min_buzz) & (joined["change"] >= min_change)]
    out = out.sort_values(["change", "last"], ascending=[False, False]).head(200)
    return {"rows": out.rename(columns={key: "key"}).to_dict(orient="records")}


@app.get("/price/{ticker}")
def get_price(ticker: str, days: int = 60):
    try:
        import yfinance as yf
        import pandas as pd
    except Exception as e:
        raise HTTPException(status_code=501, detail="yfinance not installed")
    period = f"{max(1, days)}d"
    try:
        data = yf.Ticker(ticker.upper()).history(period=period, interval="1d")
        if data is None or data.empty:
            return {"rows": []}
        data = data.reset_index()
        data["date"] = pd.to_datetime(data["Date"]).dt.date.astype(str)
        out = data[["date", "Close"]].rename(columns={"Close": "close"}).to_dict(orient="records")
        return {"rows": out}
    except Exception:
        return {"rows": []}


@app.get("/export/{what}.csv")
def export_csv(what: str, days: int = 7):
    import pandas as pd
    from fastapi.responses import Response

    if what == "daily_ticker":
        df = dbmod.load_recent_daily("daily_ticker", days=days, db_path=DB_PATH)
    elif what == "daily_topic":
        df = dbmod.load_recent_daily("daily_topic", days=days, db_path=DB_PATH)
    else:
        raise HTTPException(status_code=400, detail="unknown export type")
    csv = df.to_csv(index=False)
    return Response(content=csv, media_type="text/csv")
