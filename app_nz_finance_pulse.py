# app_nz_finance_pulse_enhanced.py — US Market Pulse (No API)
# Streamlit app: pulls Reddit JSON/RSS (no keys), tags US tickers & topics,
# sentiment via FinanceBERT (if installed) or VADER fallback, computes Buzz,
# shows Top tables & charts, sample-posts expanders, and allows confidence filters.

import os, re, time, datetime as dt
import requests, feedparser
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import streamlit as st

# ---------------- CONFIG ----------------
SUBS_DEFAULT = ["stocks", "investing", "wallstreetbets", "StockMarket", "ETFs", "options", "personalfinance"]
LOOKBACK_DAYS_DEFAULT = 14
USER_AGENT = "USTrendPulseBot/1.0 (student project; contact: you@example.com)"

# Base US dictionary (extend via UI). Keep minimal; users add more in sidebar.
US_ENTITIES = [
]

TOPIC_KEYWORDS = {
    "Retirement": ["401k","roth ira","traditional ira","retirement","pension"],
    "Housing":   ["mortgage","mortgages","refi","refinance","fixed","arm","housing","home prices","rent"],
    "Brokers":   ["robinhood","etrade","fidelity","schwab","td ameritrade","webull","platform","outage"],
    "Rates/Fed": ["fed","fomc","rate hike","rate cut","inflation","cpi","ppi","jerome powell"],
    "ETFs":      ["etf","spy","qqq","vti","voo","vanguard","s&p 500","nasdaq"],
    "Options":   ["options","calls","puts","gamma","theta","covered call","wheel"],
}

# ---------------- Sentiment backends ----------------
def load_vader():
    try:
        from nltk.sentiment import SentimentIntensityAnalyzer
        return SentimentIntensityAnalyzer()
    except Exception:
        return None

def make_finbert():
    """Return (pipeline_func, label_names) or (None, None) if transformers/torch missing."""
    try:
        from transformers import AutoTokenizer, AutoModelForSequenceClassification, TextClassificationPipeline
        import torch
        tok = AutoTokenizer.from_pretrained("ProsusAI/finbert")
        mdl = AutoModelForSequenceClassification.from_pretrained("ProsusAI/finbert")
        device = 0 if torch.cuda.is_available() else -1
        pipe = TextClassificationPipeline(model=mdl, tokenizer=tok, device=device, return_all_scores=False)
        def score_batch(texts, batch_size=32):
            out = []
            for i in range(0, len(texts), batch_size):
                batch = texts[i:i+batch_size]
                preds = pipe(batch, truncation=True, max_length=256)
                for r in preds:
                    label = r["label"].lower(); s = r["score"]
                    if "positive" in label: out.append(+s)
                    elif "negative" in label: out.append(-s)
                    else: out.append(0.0)
            return np.array(out, dtype=float)
        return score_batch, ["positive","neutral","negative"]
    except Exception:
        return None, None

def sentiment_scores(texts, prefer_finbert=True):
    """Return np.array sentiment in [-1,1] using FinBERT if available, else VADER."""
    texts = [t if isinstance(t,str) else "" for t in texts]
    if prefer_finbert:
        finbert_func, _ = make_finbert()
        if finbert_func:
            try:
                return finbert_func(texts)
            except Exception:
                pass
    sia = load_vader()
    if sia is None:
        return np.zeros(len(texts), dtype=float)
    return np.array([sia.polarity_scores(t)["compound"] for t in texts], dtype=float)

# ---------------- Entity & topic tagging ----------------
def build_entity_patterns(entities):
    """
    - Exact ticker: case-sensitive, \bTICKER\b
    - Names/aliases: case-insensitive, but if alias starts with a non-word
      like '$AAPL' or '#NVDA', use (?<!\w) at the left edge instead of \b.
    """
    pats = []
    for tkr, name, aliases in entities:
        # exact ticker, case-sensitive
        pats.append((tkr, re.compile(r"\b" + re.escape(tkr) + r"\b")))

        tokens = [name] + (aliases or [])
        for tok in tokens:
            tok = (tok or "").strip()
            if not tok:
                continue
            starts_nonword = bool(re.match(r"^\W", tok))  # $, #, etc.
            left = r"(?<!\w)" if starts_nonword else r"\b"
            right = r"\b"
            pats.append((tkr, re.compile(left + re.escape(tok) + right, re.I)))
    return pats

def tag_tickers(text, patterns):
    hits = set()
    for tkr, pat in patterns:
        if pat.search(text):
            hits.add(tkr)
    return list(hits)

def tag_topics(text):
    t = text.lower(); found = set()
    for topic, kws in TOPIC_KEYWORDS.items():
        for kw in kws:
            if re.search(r"\\b" + re.escape(kw) + r"\\b", t):
                found.add(topic); break
    return list(found)

# ---------------- Fetcher (JSON first, RSS fallback) ----------------
def rss_urls(sub):
    return [
        f"https://www.reddit.com/r/{sub}/.rss",
        f"https://www.reddit.com/r/{sub}/new/.rss",
        f"https://www.reddit.com/r/{sub}/top/.rss?t=week",
        f"https://old.reddit.com/r/{sub}/top/.rss?t=week",
        f"https://old.reddit.com/r/{sub}/new/.rss",
    ]

def fetch_posts(subs, lookback_days=LOOKBACK_DAYS_DEFAULT):
    rows = []
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, application/rss+xml;q=0.9, */*;q=0.5"}
    deadline = dt.datetime.utcnow() - dt.timedelta(days=lookback_days)

    def fetch_json(sub):
        got = []
        urls = [
            f"https://api.reddit.com/r/{sub}/new?limit=100&raw_json=1",
            f"https://api.reddit.com/r/{sub}/top?limit=100&t=month&raw_json=1",
            f"https://www.reddit.com/r/{sub}/new.json?limit=100&raw_json=1",
        ]
        for url in urls:
            try:
                r = requests.get(url, headers=headers, timeout=15)
                if r.status_code != 200: continue
                data = r.json()
                for ch in data.get("data", {}).get("children", []):
                    d = ch.get("data", {})
                    ts = d.get("created_utc")
                    if not isinstance(ts, (int, float)): continue
                    dt_pub = dt.datetime.utcfromtimestamp(ts)
                    if dt_pub < deadline: continue
                    got.append({
                        "subreddit": sub,
                        "title": re.sub(r"\s+", " ", d.get("title","")).strip(),
                        "link": "https://www.reddit.com" + d.get("permalink",""),
                        "published": dt_pub.isoformat(),
                        "date": dt_pub.date(),
                        "score": d.get("score", 1),
                        "num_comments": d.get("num_comments", 0),
                        "selftext": d.get("selftext", ""),
                    })
            except Exception:
                pass
            time.sleep(0.25)
        return got

    def fetch_rss_one(sub):
        got = []
        for url in rss_urls(sub):
            try:
                r = requests.get(url, headers=headers, timeout=15)
                if r.status_code != 200: continue
                feed = feedparser.parse(r.text)
                for e in feed.entries:
                    pp = getattr(e, "published_parsed", None) or getattr(e, "updated_parsed", None)
                    if not pp: continue
                    dt_pub = dt.datetime(*pp[:6])
                    if dt_pub < deadline: continue
                    got.append({
                        "subreddit": sub,
                        "title": re.sub(r"\s+", " ", getattr(e, "title", "")).strip(),
                        "link": getattr(e, "link", ""),
                        "published": getattr(e, "published", getattr(e, "updated","")),
                        "date": dt_pub.date(),
                        "score": 1,
                        "num_comments": 0,
                        "selftext": "",
                    })
            except Exception:
                pass
            time.sleep(0.25)
        return got

    for sub in subs:
        sub = sub.strip()
        if not sub: continue
        got = fetch_json(sub)
        if not got: got = fetch_rss_one(sub)
        rows.extend(got)

    df = pd.DataFrame(rows).drop_duplicates(subset=["link"]).reset_index(drop=True)
    return df

# ---------------- Buzz computation ----------------
def zscore(arr):
    mu = np.nanmean(arr); sd = np.nanstd(arr)
    if not np.isfinite(sd) or sd == 0: return np.zeros_like(arr, dtype=float)
    return (arr - mu) / sd

def compute_buzz(df, comment_weight=0.5, sent_weight=0.20):
    # explode lists
    d_t = df.explode("tickers").dropna(subset=["tickers"]) if "tickers" in df else pd.DataFrame()
    d_p = df.explode("topics").dropna(subset=["topics"]) if "topics" in df else pd.DataFrame()

    tg = pd.DataFrame(columns=["tickers","date","posts","engagement","comments","sent","n_z","eng_z","buzz"])
    if not d_t.empty:
        tg = (d_t.groupby(["tickers","date"])\
                .agg(posts=("title","count"),
                     engagement=("score","sum"),
                     comments=("num_comments","sum"),
                     sent=("sent","mean"))\
                .reset_index()\
                .sort_values(["tickers","date"]))
        tg["eng_raw"] = tg["engagement"] + comment_weight * tg["comments"]
        tg["n_z"] = tg.groupby("tickers")["posts"].transform(zscore)
        tg["eng_z"] = tg.groupby("tickers")["eng_raw"].transform(zscore)
        tg["buzz"] = 0.45*tg["n_z"] + 0.35*tg["eng_z"] + sent_weight*tg["sent"]

    pg = pd.DataFrame(columns=["topics","date","posts","engagement","comments","sent","n_z","eng_z","buzz"])
    if not d_p.empty:
        pg = (d_p.groupby(["topics","date"])\
                .agg(posts=("title","count"),
                     engagement=("score","sum"),
                     comments=("num_comments","sum"),
                     sent=("sent","mean"))\
                .reset_index()\
                .sort_values(["topics","date"]))
        pg["eng_raw"] = pg["engagement"] + comment_weight * pg["comments"]
        pg["n_z"] = pg.groupby("topics")["posts"].transform(zscore)
        pg["eng_z"] = pg.groupby("topics")["eng_raw"].transform(zscore)
        pg["buzz"] = 0.45*pg["n_z"] + 0.35*pg["eng_z"] + sent_weight*pg["sent"]
    return tg, pg

# ---------------- Plot helpers ----------------
def plot_buzz_time(df, key_col, title):
    if df.empty:
        fig, ax = plt.subplots(figsize=(8,3)); ax.text(0.5,0.5,"No data", ha="center"); ax.axis("off"); return fig
    last = df["date"].max()
    mask = df["date"] >= (pd.to_datetime(last) - pd.Timedelta(days=7)).date()
    last7 = df[mask]
    if last7.empty: last7 = df
    top_keys = (last7.groupby(key_col)["buzz"].mean().sort_values(ascending=False).head(8).index.tolist())
    sub = last7[last7[key_col].isin(top_keys)]
    fig, ax = plt.subplots(figsize=(9,3.6))
    for k in top_keys:
        dsub = sub[sub[key_col]==k]
        ax.plot(dsub["date"], dsub["buzz"], label=k)
    ax.set_title(title); ax.set_ylabel("Buzz"); ax.legend(ncol=4, fontsize=8)
    fig.tight_layout();
    return fig

# ---------------- Streamlit UI ----------------
st.set_page_config("US Retail Investor Pulse — RSS + FinanceBERT", layout="wide")
st.title("US Retail Investor Pulse — Reddit Trend Watch (No API)")
st.caption("Pulls Reddit JSON/RSS (no keys), tags US tickers/topics, runs FinanceBERT (if installed) or VADER, and computes a Buzz score.")

with st.sidebar:
    st.header("Settings")
    subs = st.text_input("Subreddits (comma-sep)", ",".join(SUBS_DEFAULT)).split(",")
    subs = [s.strip() for s in subs if s.strip()]
    lookback = st.slider("Lookback (days)", 7, 30, LOOKBACK_DAYS_DEFAULT, 1)
    prefer_finbert = st.checkbox("Prefer FinanceBERT (fall back to VADER if unavailable)", True)
    min_posts = st.slider("Min posts to show (confidence)", 1, 10, 3, 1)
    comment_w = st.slider("Comment weight in engagement", 0.0, 2.0, 0.5, 0.1)
    sent_w = st.slider("Sentiment weight in Buzz", 0.0, 0.5, 0.20, 0.05)
    extra_dic = st.text_area("Extra tickers (TICKER|Name|alias1|alias2… per line)",
                             "AAPL|Apple|apple|$AAPL\nMSFT|Microsoft|microsoft|$MSFT\nNVDA|NVIDIA|nvidia|$NVDA\nAMZN|Amazon|amazon|$AMZN\nGOOGL|Alphabet|google|$GOOGL|GOOG|$GOOG\nMETA|Meta Platforms|facebook|fb|$META\nTSLA|Tesla|tesla|$TSLA\nSPY|SPDR S&P 500 ETF|spy|$SPY\nQQQ|Invesco QQQ|qqq|$QQQ\nVTI|Vanguard Total Stock Market ETF|vti|$VTI")
    run_btn = st.button("Fetch & Analyze", use_container_width=True)
    st.markdown("---")
    st.caption("Tip: FinanceBERT requires transformers + torch. If not installed, the app will use VADER automatically.")

# prepare dictionary
entities = list(US_ENTITIES)
if extra_dic.strip():
    for line in extra_dic.strip().splitlines():
        parts = [p.strip() for p in line.split("|") if p.strip()]
        if len(parts) >= 2:
            ticker = parts[0].upper(); name = parts[1]; aliases = parts[2:]
            entities.append((ticker, name, aliases))

if run_btn:
    with st.spinner("Fetching posts…"):
        posts = fetch_posts(subs, lookback_days=lookback)

    if posts.empty:
        st.warning("No posts returned. Try increasing lookback or check network.")
        st.stop()

    # Use title + first 600 chars of body for tagging/sentiment
    body = posts["selftext"] if "selftext" in posts.columns else ""
    text = posts["title"].fillna("") + " " + pd.Series(body).fillna("").str.slice(0, 600)

    posts["sent"]    = sentiment_scores(text.tolist(), prefer_finbert=prefer_finbert)
    pats             = build_entity_patterns(entities)
    posts["tickers"] = text.apply(lambda t: tag_tickers(t, pats))
    posts["topics"]  = text.apply(tag_topics)

    # compute buzz with chosen weights
    tg, pg = compute_buzz(posts, comment_weight=comment_w, sent_weight=sent_w)

    # top tables (last 7 days window) with confidence filter
    st.subheader("Top Tickers & Topics (last ~7 days)")
    col1, col2, col3 = st.columns([1.2,1.2,0.9])

    with col1:
        if tg.empty:
            st.info("No tickers detected — extend the dictionary or fetch more posts.")
        else:
            last = tg["date"].max()
            last7 = tg[tg["date"] >= (pd.to_datetime(last) - pd.Timedelta(days=7)).date()]
            top_tick = (last7.groupby("tickers")
                        .agg(Buzz=("buzz","mean"), AvgSent=("sent","mean"), Posts=("posts","sum"))
                        .reset_index().sort_values("Buzz", ascending=False))
            top_tick = top_tick[top_tick["Posts"] >= min_posts].head(12)
            st.dataframe(top_tick.style.format({"Buzz":"{:.2f}","AvgSent":"{:.2f}"}), use_container_width=True)
            st.download_button("Download top_tickers.csv", data=top_tick.to_csv(index=False).encode("utf-8"),
                               file_name="top_tickers.csv", mime="text/csv", use_container_width=True)

    with col2:
        if pg.empty:
            st.info("No topics detected.")
        else:
            last = pg["date"].max()
            last7 = pg[pg["date"] >= (pd.to_datetime(last) - pd.Timedelta(days=7)).date()]
            top_topics = (last7.groupby("topics")
                          .agg(Buzz=("buzz","mean"), AvgSent=("sent","mean"), Posts=("posts","sum"))
                          .reset_index().sort_values("Buzz", ascending=False))
            top_topics = top_topics[top_topics["Posts"] >= min_posts].head(12)
            st.dataframe(top_topics.style.format({"Buzz":"{:.2f}","AvgSent":"{:.2f}"}), use_container_width=True)
            st.download_button("Download top_topics.csv", data=top_topics.to_csv(index=False).encode("utf-8"),
                               file_name="top_topics.csv", mime="text/csv", use_container_width=True)

    # tiny debug counters
    posts["has_ticker"] = posts["tickers"].apply(lambda xs: bool(xs))
    posts["has_topic"]  = posts["topics"].apply(lambda xs: bool(xs))

    with col3:
        st.metric("Posts", len(posts))
        st.metric("With tickers", int(posts["has_ticker"].sum()))
        st.metric("With topics", int(posts["has_topic"].sum()))
        st.metric("Subs", len(set(posts["subreddit"])))
        st.metric("Window (days)", lookback)
        st.download_button("Download raw posts (CSV)", data=posts.to_csv(index=False).encode("utf-8"),
                           file_name="posts.csv", mime="text/csv", use_container_width=True)

    # Sample posts expanders for live fact-check
    with st.expander("Show sample posts for top tickers"):
        if not tg.empty and not posts.empty:
            sel = []
            if 'top_tick' in locals() and not top_tick.empty:
                sel = top_tick["tickers"].head(5).tolist()
            sample = posts.copy()
            sample["has"] = sample["tickers"].apply(lambda xs: any(t in (xs or []) for t in sel))
            st.write(sample.loc[sample["has"], ["date","subreddit","title","link"]].head(12))
    with st.expander("Show sample posts for top topics"):
        if not pg.empty and not posts.empty:
            sel = []
            if 'top_topics' in locals() and not top_topics.empty:
                sel = top_topics["topics"].head(5).tolist()
            sample = posts.copy()
            sample["has"] = sample["topics"].apply(lambda xs: any(t in (xs or []) for t in sel))
            st.write(sample.loc[sample["has"], ["date","subreddit","title","link"]].head(12))

    # charts
    st.markdown("---")
    c1, c2 = st.columns(2)
    with c1:
        fig1 = plot_buzz_time(tg, "tickers", "Ticker Buzz (last ~7 days)")
        st.pyplot(fig1, use_container_width=True)
    with c2:
        fig2 = plot_buzz_time(pg, "topics", "Topic Buzz (last ~7 days)")
        st.pyplot(fig2, use_container_width=True)

    # save PNGs for your report
    fig1.savefig("ticker_buzz.png", dpi=160, bbox_inches="tight")
    fig2.savefig("topic_buzz.png", dpi=160, bbox_inches="tight")
    st.success("Saved charts: ticker_buzz.png, topic_buzz.png (in current folder)")
else:
    st.info("Set your subreddits and click **Fetch & Analyze**. Default US subs and a 14-day window are prefilled.")
