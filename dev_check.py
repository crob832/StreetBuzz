"""
Lightweight backend self-check invoking analysis directly (no network).
It stubs out Reddit fetching and runs analyze() end-to-end quickly.
Run:  python dev_check.py
"""

import time
import pandas as pd

from core import analysis


def make_fake_posts():
    now = pd.Timestamp.utcnow()
    rows = [
        {
            "subreddit": "stocks",
            "title": "Apple launches new product",
            "link": "https://www.reddit.com/r/stocks/comments/xyz",
            "published": now.isoformat(),
            "date": now.date(),
            "score": 123,
            "num_comments": 45,
            "selftext": "Discussion about $AAPL and market reaction.",
        },
        {
            "subreddit": "investing",
            "title": "NVDA earnings beat expectations",
            "link": "https://www.reddit.com/r/investing/comments/abc",
            "published": now.isoformat(),
            "date": now.date(),
            "score": 210,
            "num_comments": 80,
            "selftext": "$NVDA outlook remains strong.",
        },
    ]
    return pd.DataFrame(rows)


def main():
    # Stub network fetch to avoid hitting Reddit
    analysis.fetch_posts = lambda subs, lookback_days=14: make_fake_posts()

    t0 = time.time()
    # Directly call analyze()
    res = analysis.analyze(
        subs=["stocks"],
        lookback=7,
        prefer_finbert=True,
        min_posts=1,
        comment_w=0.5,
        sent_w=0.2,
        extra_dic="AAPL|Apple|$AAPL\nNVDA|NVIDIA|$NVDA",
        include_comments=False,
        include_news=False,
        news_feeds=None,
    )
    t1 = time.time()
    print("analyze() elapsed:", round(t1 - t0, 3), "s")
    print("kpis:", res.get("kpis"))
    print("topTickers count:", len(res.get("topTickers", [])))


if __name__ == "__main__":
    main()
