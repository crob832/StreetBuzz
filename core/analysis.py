import re
import os
import time
import concurrent.futures as futures
import datetime as dt
from typing import List, Tuple, Dict, Any, Optional

import numpy as np
import pandas as pd
import requests
import feedparser

# ---------------- CONFIG (US) ----------------
SUBS_DEFAULT = ["stocks", "investing", "wallstreetbets", "StockMarket", "ETFs", "options", "personalfinance"]
LOOKBACK_DAYS_DEFAULT = 14
USER_AGENT = "USTrendPulseAPI/1.0 (student project; contact: you@example.com)"
# Tunables to control fetch behavior in flaky networks
FETCH_TIMEOUT = int(os.getenv("PULSE_FETCH_TIMEOUT", "8"))  # seconds
RSS_MAX_PER_SUB = int(os.getenv("PULSE_RSS_MAX", "2"))  # try at most N RSS URLs per sub
DISABLE_RSS_FALLBACK = os.getenv("PULSE_DISABLE_RSS", "0").lower() in {"1", "true", "yes"}

# Base US dictionary (extend via UI)
US_ENTITIES: List[Tuple[str, str, List[str]]] = []

# Ambiguity guard: common-English words that are also tickers. For these,
# do NOT add a plain \bTICKER\b pattern; match cashtags or explicit aliases only.
AMBIGUOUS_TICKERS = {
    # examples: expand from a curated list as needed
    "A", "I", "IT", "ALL", "FOR", "CAT", "ONE", "ON", "OR", "BY", "DO", "GO", "NOW",
    "CAN", "BEST", "LOVE", "SAVE", "REAL", "RUN", "LIFE", "OPEN",
}

# Per-subreddit ticker ignore sets (drop matches post-tagging)
SUB_IGNORE: Dict[str, set] = {
    # Example: personal finance subs often use generic words
    "personalfinance": {"ALL", "IT", "FOR", "LOVE", "SAVE"},
    "stocks": {"ALL", "IT"},
}

TOPIC_KEYWORDS = {
    "Retirement": ["401k", "roth ira", "traditional ira", "retirement", "pension"],
    "Housing": [
        "mortgage",
        "mortgages",
        "refi",
        "refinance",
        "fixed",
        "arm",
        "housing",
        "home prices",
        "rent",
    ],
    "Brokers": [
        "robinhood",
        "etrade",
        "fidelity",
        "schwab",
        "td ameritrade",
        "webull",
        "platform",
        "outage",
    ],
    "Rates/Fed": ["fed", "fomc", "rate hike", "rate cut", "inflation", "cpi", "ppi", "jerome powell"],
    "ETFs": ["etf", "spy", "qqq", "vti", "voo", "vanguard", "s&p 500", "nasdaq"],
    "Options": ["options", "calls", "puts", "gamma", "theta", "covered call", "wheel"],
}

# minimal stopwords for keywording
STOPWORDS = set(
    "the a an and or for with without into from to on of in at by as is are was were be been it this that those these there here over under about your my our their its you we they i not just more most less very too also if then else than when while who what where how why can could should would may might will wont dont does do did have has had".split()
)


# ---------------- Sentiment backends ----------------
_VADER_SINGLETON = None


def load_vader():
    global _VADER_SINGLETON
    if _VADER_SINGLETON is not None:
        return _VADER_SINGLETON
    try:
        from nltk.sentiment import SentimentIntensityAnalyzer

        _VADER_SINGLETON = SentimentIntensityAnalyzer()
        return _VADER_SINGLETON
    except Exception:
        _VADER_SINGLETON = None
        return None


_FINBERT_SINGLETON = None


def make_finbert(max_length: int = 160, batch_size: int = 64):
    """Return (pipeline_func, label_names) or (None, None). Cached singleton for speed."""
    global _FINBERT_SINGLETON
    if _FINBERT_SINGLETON is not None:
        return _FINBERT_SINGLETON
    try:
        from transformers import (
            AutoTokenizer,
            AutoModelForSequenceClassification,
            TextClassificationPipeline,
        )
        import torch

        # Avoid surprise network downloads which can hang for minutes.
        # Respect env override PULSE_HF_LOCAL_ONLY (default: true)
        local_only = os.getenv("PULSE_HF_LOCAL_ONLY", "1").lower() in {"1", "true", "yes"}
        tok = AutoTokenizer.from_pretrained(
            "ProsusAI/finbert",
            local_files_only=local_only,
        )
        mdl = AutoModelForSequenceClassification.from_pretrained(
            "ProsusAI/finbert",
            local_files_only=local_only,
        )

        device = 0 if torch.cuda.is_available() else -1

        # Optional speed-ups on GPU
        if device == 0:
            try:
                mdl = mdl.half()
            except Exception:
                pass
        mdl.eval()

        pipe = TextClassificationPipeline(
            model=mdl, tokenizer=tok, device=device, return_all_scores=False
        )

        def score_batch(texts: List[str], batch_size_: int = batch_size):
            # Deduplicate to avoid repeated inference on identical strings
            idx_map: Dict[str, int] = {}
            uniq: List[str] = []
            order: List[int] = []
            for t in texts:
                key = t if isinstance(t, str) else ""
                if key in idx_map:
                    order.append(idx_map[key])
                else:
                    idx = len(uniq)
                    idx_map[key] = idx
                    uniq.append(key)
                    order.append(idx)

            scores = np.zeros(len(uniq), dtype=float)
            for i in range(0, len(uniq), batch_size_):
                batch = uniq[i : i + batch_size_]
                preds = pipe(batch, truncation=True, max_length=max_length)
                for j, r in enumerate(preds):
                    label = r["label"].lower()
                    s = r["score"]
                    if "positive" in label:
                        scores[i + j] = +s
                    elif "negative" in label:
                        scores[i + j] = -s
                    else:
                        scores[i + j] = 0.0

            return scores[np.array(order, dtype=int)]

        _FINBERT_SINGLETON = (score_batch, ["positive", "neutral", "negative"])
        return _FINBERT_SINGLETON
    except Exception:
        _FINBERT_SINGLETON = (None, None)
        return _FINBERT_SINGLETON


def sentiment_scores(texts: List[str], prefer_finbert: bool = True) -> np.ndarray:
    """Return np.array sentiment in [-1,1] using FinBERT if available, else VADER."""
    texts = [t if isinstance(t, str) else "" for t in texts]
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
def build_entity_patterns(entities: List[Tuple[str, str, List[str]]]):
    """
    - Exact ticker: case-sensitive, \bTICKER\b
    - Names/aliases: case-insensitive, but if alias starts with a non-word
      like '$AAPL' or '#NVDA', use (?<!\w) at the left edge instead of \b.
    """
    pats = []
    for tkr, name, aliases in entities:
        # exact ticker, case-sensitive (skip for ambiguous tickers)
        if tkr not in AMBIGUOUS_TICKERS:
            pats.append((tkr, re.compile(r"\b" + re.escape(tkr) + r"\b")))

        # always include cashtag alias automatically
        tokens = [name] + (aliases or []) + [f"${tkr}"]
        for tok in tokens:
            tok = (tok or "").strip()
            if not tok:
                continue
            starts_nonword = bool(re.match(r"^\W", tok))  # $, #, etc.
            left = r"(?<!\w)" if starts_nonword else r"\b"
            right = r"\b"
            pats.append((tkr, re.compile(left + re.escape(tok) + right, re.I)))
    return pats


def tag_tickers(text: str, patterns) -> List[str]:
    hits = set()
    for tkr, pat in patterns:
        if pat.search(text):
            hits.add(tkr)
    return list(hits)


def load_us_symbol_csv(path: str) -> List[Tuple[str, str, List[str]]]:
    out: List[Tuple[str, str, List[str]]] = []
    try:
        if not os.path.exists(path):
            return out
        df = pd.read_csv(path)
        # expected columns: ticker, name, aliases (optional, pipe- or comma-separated)
        for _, r in df.iterrows():
            tkr = str(r.get("ticker", "")).strip().upper()
            name = str(r.get("name", "")).strip()
            aliases_raw = r.get("aliases", "")
            if not tkr or not name:
                continue
            aliases: List[str] = []
            if isinstance(aliases_raw, str) and aliases_raw.strip():
                # split on '|' or ','
                parts = re.split(r"[|,]", aliases_raw)
                aliases = [p.strip() for p in parts if p.strip()]
            out.append((tkr, name, aliases))
        return out
    except Exception:
        return out


def tag_topics(text: str) -> List[str]:
    t = text.lower()
    found = set()
    for topic, kws in TOPIC_KEYWORDS.items():
        for kw in kws:
            if re.search(r"\b" + re.escape(kw) + r"\b", t):
                found.add(topic)
                break
    return list(found)


# ---------------- Fetcher (JSON first, RSS fallback) ----------------
def rss_urls(sub: str) -> List[str]:
    urls = [
        f"https://www.reddit.com/r/{sub}/.rss",
        f"https://www.reddit.com/r/{sub}/new/.rss",
        f"https://www.reddit.com/r/{sub}/top/.rss?t=week",
        f"https://old.reddit.com/r/{sub}/top/.rss?t=week",
        f"https://old.reddit.com/r/{sub}/new/.rss",
    ]
    # Limit RSS attempts per sub to reduce worst-case time
    return urls[: max(0, RSS_MAX_PER_SUB)]


def fetch_posts(subs: List[str], lookback_days: int = LOOKBACK_DAYS_DEFAULT) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, application/rss+xml;q=0.9, */*;q=0.5",
    }
    deadline = dt.datetime.utcnow() - dt.timedelta(days=lookback_days)
    session = requests.Session()

    json_urls_per_sub = lambda sub: [
        f"https://api.reddit.com/r/{sub}/new?limit=100&raw_json=1",
        f"https://www.reddit.com/r/{sub}/new.json?limit=100&raw_json=1",
    ]

    def fetch_json_url(sub: str, url: str) -> List[Dict[str, Any]]:
        got: List[Dict[str, Any]] = []
        try:
            r = session.get(url, headers=headers, timeout=FETCH_TIMEOUT)
            if r.status_code != 200:
                return got
            data = r.json()
            for ch in data.get("data", {}).get("children", []):
                d = ch.get("data", {})
                ts = d.get("created_utc")
                if not isinstance(ts, (int, float)):
                    continue
                dt_pub = dt.datetime.utcfromtimestamp(ts)
                if dt_pub < deadline:
                    continue
                got.append(
                    {
                        "subreddit": sub,
                        "title": re.sub(r"\s+", " ", d.get("title", "")).strip(),
                        "link": "https://www.reddit.com" + d.get("permalink", ""),
                        "published": dt_pub.isoformat(),
                        "date": dt_pub.date(),
                        "score": d.get("score", 1),
                        "num_comments": d.get("num_comments", 0),
                        "selftext": d.get("selftext", ""),
                    }
                )
        except Exception:
            return []
        return got

    def fetch_rss_one(sub: str) -> List[Dict[str, Any]]:
        got: List[Dict[str, Any]] = []
        for url in rss_urls(sub):
            try:
                r = session.get(url, headers=headers, timeout=FETCH_TIMEOUT)
                if r.status_code != 200:
                    continue
                feed = feedparser.parse(r.text)
                for e in feed.entries:
                    pp = getattr(e, "published_parsed", None) or getattr(e, "updated_parsed", None)
                    if not pp:
                        continue
                    dt_pub = dt.datetime(*pp[:6])
                    if dt_pub < deadline:
                        continue
                    got.append(
                        {
                            "subreddit": sub,
                            "title": re.sub(r"\s+", " ", getattr(e, "title", "")).strip(),
                            "link": getattr(e, "link", ""),
                            "published": getattr(e, "published", getattr(e, "updated", "")),
                            "date": dt_pub.date(),
                            "score": 1,
                            "num_comments": 0,
                            "selftext": "",
                        }
                    )
            except Exception:
                pass
        return got

    # Submit JSON fetches concurrently
    tasks = []
    with futures.ThreadPoolExecutor(max_workers=min(16, max(4, len(subs) * 2))) as ex:
        for sub in subs:
            sub = sub.strip()
            if not sub:
                continue
            for url in json_urls_per_sub(sub):
                tasks.append(ex.submit(fetch_json_url, sub, url))
        for f in futures.as_completed(tasks):
            try:
                rows.extend(f.result() or [])
            except Exception:
                pass

    # For subs that returned nothing, try RSS concurrently (optional)
    got_subs = {r["subreddit"] for r in rows}
    if not DISABLE_RSS_FALLBACK:
        rss_tasks = []
        with futures.ThreadPoolExecutor(max_workers=min(10, len(subs))) as ex:
            for sub in subs:
                if sub not in got_subs:
                    rss_tasks.append(ex.submit(fetch_rss_one, sub))
            for f in futures.as_completed(rss_tasks):
                try:
                    rows.extend(f.result() or [])
                except Exception:
                    pass

    df = pd.DataFrame(rows).drop_duplicates(subset=["link"]).reset_index(drop=True)
    return df


def dedup_posts(df: pd.DataFrame) -> pd.DataFrame:
    if df is None or df.empty:
        return df
    def norm(s: str) -> str:
        s = (s or "").lower()
        s = re.sub(r"https?://\S+", " ", s)
        s = re.sub(r"[^a-z0-9\s$#]+", " ", s)
        s = re.sub(r"\s+", " ", s).strip()
        return s
    df = df.copy()
    df["_norm"] = df["title"].astype(str).apply(norm)
    df = df.drop_duplicates(subset=["_norm"]).drop(columns=["_norm"])  # lightweight similarity via normalized title
    return df


def fetch_top_comments(permalink: str, headers: Dict[str, str], limit: int = 50, min_score: int = 10, max_chars: int = 600) -> str:
    """Fetch top comments for a post via public JSON. Returns a concatenated string."""
    try:
        url = f"https://api.reddit.com{permalink}.json?limit={limit}&raw_json=1"
        r = requests.get(url, headers=headers, timeout=max(5, FETCH_TIMEOUT))
        if r.status_code != 200:
            return ""
        data = r.json()
        if not isinstance(data, list) or len(data) < 2:
            return ""
        comments = data[1].get("data", {}).get("children", [])
        texts = []
        for ch in comments:
            d = ch.get("data", {})
            if d.get("score", 0) >= min_score and not d.get("stickied", False):
                body = d.get("body", "")
                if body:
                    texts.append(body)
            if len(texts) >= limit:
                break
        out = " \n".join(texts)
        return out[:max_chars]
    except Exception:
        return ""


def fetch_rss_feeds(urls: List[str], headers: Dict[str, str], lookback_days: int) -> pd.DataFrame:
    rows: List[Dict[str, Any]] = []
    deadline = dt.datetime.utcnow() - dt.timedelta(days=lookback_days)
    for url in urls:
        try:
            r = requests.get(url, headers=headers, timeout=max(8, FETCH_TIMEOUT))
            if r.status_code != 200:
                continue
            feed = feedparser.parse(r.text)
            for e in feed.entries:
                pp = getattr(e, "published_parsed", None) or getattr(e, "updated_parsed", None)
                if not pp:
                    continue
                dt_pub = dt.datetime(*pp[:6])
                if dt_pub < deadline:
                    continue
                title = re.sub(r"\s+", " ", getattr(e, "title", "")).strip()
                link = getattr(e, "link", "")
                source = getattr(getattr(feed, "feed", {}), "title", "news") or "news"
                rows.append({
                    "subreddit": source,
                    "title": title,
                    "link": link,
                    "published": getattr(e, "published", getattr(e, "updated", "")),
                    "date": dt_pub.date(),
                    "score": 1,
                    "num_comments": 0,
                    "selftext": "",
                })
        except Exception:
            pass
        time.sleep(0.2)
    return pd.DataFrame(rows)


# ---------------- Buzz computation ----------------
def zscore(arr: pd.Series) -> pd.Series:
    mu = np.nanmean(arr)
    sd = np.nanstd(arr)
    if not np.isfinite(sd) or sd == 0:
        return np.zeros_like(arr, dtype=float)
    return (arr - mu) / sd


def compute_buzz(df: pd.DataFrame, comment_weight: float = 0.5, sent_weight: float = 0.20):
    d_t = df.explode("tickers").dropna(subset=["tickers"]) if "tickers" in df else pd.DataFrame()
    d_p = df.explode("topics").dropna(subset=["topics"]) if "topics" in df else pd.DataFrame()

    tg = pd.DataFrame(columns=["tickers", "date", "posts", "engagement", "comments", "sent", "n_z", "eng_z", "buzz"])
    if not d_t.empty:
        tg = (
            d_t.groupby(["tickers", "date"]) \
                .agg(
                    posts=("title", "count"),
                    engagement=("score", "sum"),
                    comments=("num_comments", "sum"),
                    sent=("sent", "mean"),
                ) \
                .reset_index() \
                .sort_values(["tickers", "date"])
        )
        tg["eng_raw"] = tg["engagement"] + comment_weight * tg["comments"]
        tg["n_z"] = tg.groupby("tickers")["posts"].transform(zscore)
        tg["eng_z"] = tg.groupby("tickers")["eng_raw"].transform(zscore)
        tg["buzz"] = 0.45 * tg["n_z"] + 0.35 * tg["eng_z"] + sent_weight * tg["sent"]

    pg = pd.DataFrame(columns=["topics", "date", "posts", "engagement", "comments", "sent", "n_z", "eng_z", "buzz"])
    if not d_p.empty:
        pg = (
            d_p.groupby(["topics", "date"]) \
                .agg(
                    posts=("title", "count"),
                    engagement=("score", "sum"),
                    comments=("num_comments", "sum"),
                    sent=("sent", "mean"),
                ) \
                .reset_index() \
                .sort_values(["topics", "date"])
        )
        pg["eng_raw"] = pg["engagement"] + comment_weight * pg["comments"]
        pg["n_z"] = pg.groupby("topics")["posts"].transform(zscore)
        pg["eng_z"] = pg.groupby("topics")["eng_raw"].transform(zscore)
        pg["buzz"] = 0.45 * pg["n_z"] + 0.35 * pg["eng_z"] + sent_weight * pg["sent"]
    return tg, pg


def _extract_keywords(texts: List[str], top_n: int = 10) -> List[Tuple[str, int]]:
    counts: Dict[str, int] = {}
    bigrams: Dict[str, int] = {}
    for t in texts:
        t = (t or "").lower()
        # keep letters, numbers, $ and # markers
        tokens = [w for w in re.findall(r"[#$]?[a-z0-9]+", t) if w and w not in STOPWORDS and len(w) > 2]
        for w in tokens:
            counts[w] = counts.get(w, 0) + 1
        for i in range(len(tokens) - 1):
            bg = f"{tokens[i]} {tokens[i+1]}"
            bigrams[bg] = bigrams.get(bg, 0) + 1
    top_words = sorted(counts.items(), key=lambda x: x[1], reverse=True)[: top_n // 2]
    top_bi = sorted(bigrams.items(), key=lambda x: x[1], reverse=True)[: top_n // 2]
    # interleave
    combined = []
    for a, b in zip(top_words, top_bi):
        combined.append(a)
        combined.append(b)
    # if unequal
    if len(top_words) > len(top_bi):
        combined.extend(top_words[len(top_bi) :])
    else:
        combined.extend(top_bi[len(top_words) :])
    return combined[:top_n]


def _summarize_posts(posts_df: pd.DataFrame, key: str, days: int = 3) -> Dict[str, Any]:
    # posts_df contains date, subreddit, title, link, tickers
    if posts_df.empty:
        return {"key": key, "keywords": [], "samplePosts": [], "summary": ""}
    last = posts_df["date"].max()
    since = (pd.to_datetime(last) - pd.Timedelta(days=days)).date()
    mask = (posts_df["date"] >= since) & posts_df["tickers"].apply(lambda xs: key in (xs or []))
    sub = posts_df.loc[mask]
    titles = sub["title"].dropna().astype(str).tolist()
    kws = _extract_keywords(titles, top_n=10)
    sample = (
        sub.sort_values("date", ascending=False)
        .loc[:, ["date", "subreddit", "title", "link"]]
        .head(8)
        .to_dict(orient="records")
    )
    # naive summary sentence
    top_parts = [w for w, _ in kws[:4]]
    summary = (
        f"Recent discussion around {key} highlights: " + ", ".join(top_parts) + "."
        if top_parts
        else "Recent discussion shows modest activity."
    )
    return {"key": key, "keywords": kws, "samplePosts": sample, "summary": summary}


# ---------------- High-level analyze ----------------
def parse_extra_tickers(extra_dic: str) -> List[Tuple[str, str, List[str]]]:
    entities: List[Tuple[str, str, List[str]]] = []
    if not extra_dic or not extra_dic.strip():
        return entities
    for line in extra_dic.strip().splitlines():
        parts = [p.strip() for p in line.split("|") if p.strip()]
        if len(parts) >= 2:
            ticker = parts[0].upper()
            name = parts[1]
            aliases = parts[2:]
            entities.append((ticker, name, aliases))
    return entities


def analyze(
    subs: List[str],
    lookback: int,
    prefer_finbert: bool,
    min_posts: int,
    comment_w: float,
    sent_w: float,
    extra_dic: str,
    include_comments: bool = False,
    include_news: bool = False,
    news_feeds: Optional[List[str]] = None,
) -> Dict[str, Any]:
    posts = fetch_posts(subs, lookback_days=lookback)
    headers = {"User-Agent": USER_AGENT}
    if include_news and news_feeds:
        news_df = fetch_rss_feeds(news_feeds, headers=headers, lookback_days=lookback)
        if not news_df.empty:
            posts = pd.concat([posts, news_df], ignore_index=True)
    if posts.empty:
        return {
            "posts": [],
            "topTickers": [],
            "topTopics": [],
            "tickerSeries": [],
            "topicSeries": [],
            "kpis": {"posts": 0, "withTickers": 0, "withTopics": 0, "subsCount": 0, "windowDays": lookback},
        }

    # Title + first 600 chars of body
    posts = dedup_posts(posts)
    body = posts["selftext"] if "selftext" in posts.columns else ""
    base_text = posts["title"].fillna("") + " " + pd.Series(body).fillna("").str.slice(0, 600)

    # Optionally enrich with top comments (for Reddit posts only)
    text = base_text.copy()
    if include_comments and "link" in posts.columns:
        try:
            # Limit to top N posts by score to avoid latency explosion
            top_idx = posts.sort_values("score", ascending=False).head(30).index
            permalink_series = posts.loc[top_idx, "link"].astype(str).str.replace(r"https?://www.reddit.com", "", regex=True)
            extras: Dict[int, str] = {}
            for i, pl in zip(top_idx, permalink_series):
                extra = fetch_top_comments(pl, headers=headers, limit=50, min_score=10, max_chars=400)
                if extra:
                    extras[i] = extra
                time.sleep(0.15)
            # append where available
            for i, extra in extras.items():
                text.iloc[list(posts.index).index(i)] += " " + extra
        except Exception:
            pass

    # Entities
    # entities: base + optional CSV symbols + UI extras
    entities = list(US_ENTITIES)
    csv_path = os.getenv("PULSE_SYMBOLS_CSV", os.path.join("data", "us_symbols.csv"))
    entities.extend(load_us_symbol_csv(csv_path))
    entities.extend(parse_extra_tickers(extra_dic))
    pats = build_entity_patterns(entities)

    posts["sent"] = sentiment_scores(text.tolist(), prefer_finbert=prefer_finbert)
    posts["tickers"] = text.apply(lambda t: tag_tickers(t, pats))
    posts["topics"] = text.apply(tag_topics)

    # subreddit-specific ignore filter for tickers
    if "subreddit" in posts.columns:
        def drop_ignored(row):
            sub = str(row.get("subreddit", "")).lower()
            ignores = set()
            for k, v in SUB_IGNORE.items():
                if k.lower() == sub:
                    ignores = v
                    break
            return [t for t in (row.get("tickers", []) or []) if t not in ignores]
        posts["tickers"] = posts.apply(drop_ignored, axis=1)

    # Buzz
    tg, pg = compute_buzz(posts, comment_weight=comment_w, sent_weight=sent_w)

    # Window for top (last ~7 days)
    def last7(df: pd.DataFrame, key: str):
        if df.empty:
            return df
        last = df["date"].max()
        mask = df["date"] >= (pd.to_datetime(last) - pd.Timedelta(days=7)).date()
        return df[mask]

    last_tg = last7(tg, "tickers")
    last_pg = last7(pg, "topics")

    top_tick = []
    if not last_tg.empty:
        df_top = (
            last_tg.groupby("tickers")
            .agg(Buzz=("buzz", "mean"), AvgSent=("sent", "mean"), Posts=("posts", "sum"))
            .reset_index()
            .sort_values("Buzz", ascending=False)
        )
        df_top = df_top[df_top["Posts"] >= min_posts].head(20)
        top_tick = df_top.to_dict(orient="records")

    top_topics = []
    if not last_pg.empty:
        df_top = (
            last_pg.groupby("topics")
            .agg(Buzz=("buzz", "mean"), AvgSent=("sent", "mean"), Posts=("posts", "sum"))
            .reset_index()
            .sort_values("Buzz", ascending=False)
        )
        df_top = df_top[df_top["Posts"] >= min_posts].head(20)
        top_topics = df_top.to_dict(orient="records")

    # Series (unfiltered) for charts
    ticker_series = (
        tg[["tickers", "date", "buzz"]].rename(columns={"tickers": "key"}) if not tg.empty else pd.DataFrame(columns=["key", "date", "buzz"])
    )
    topic_series = (
        pg[["topics", "date", "buzz"]].rename(columns={"topics": "key"}) if not pg.empty else pd.DataFrame(columns=["key", "date", "buzz"])
    )

    # Movers: change in avg buzz (last date vs prev 3 days avg)
    def movers(df: pd.DataFrame, key_col: str):
        if df.empty:
            return []
        last_date = df["date"].max()
        prev_cut = pd.to_datetime(last_date) - pd.Timedelta(days=3)
        df_last = df[df["date"] == last_date]
        df_prev = df[(df["date"] < last_date) & (df["date"] >= prev_cut.date())]
        if df_last.empty or df_prev.empty:
            return []
        curr = df_last.groupby(key_col)["buzz"].mean().rename("last").reset_index()
        prev = df_prev.groupby(key_col)["buzz"].mean().rename("prev").reset_index()
        m = curr.merge(prev, on=key_col, how="left").fillna({"prev": 0.0})
        m["change"] = m["last"] - m["prev"]
        m = m.sort_values("change", ascending=False)
        return m.rename(columns={key_col: "key"})[["key", "last", "prev", "change"]].to_dict(orient="records")

    ticker_movers = movers(tg, "tickers")
    topic_movers = movers(pg, "topics")

    # KPIs
    has_ticker = posts["tickers"].apply(lambda xs: bool(xs))
    has_topic = posts["topics"].apply(lambda xs: bool(xs))
    kpis = {
        "posts": int(len(posts)),
        "withTickers": int(has_ticker.sum()),
        "withTopics": int(has_topic.sum()),
        "subsCount": int(len(set(posts["subreddit"]))),
        "windowDays": int(lookback),
    }

    # Convert posts for API (select relevant fields)
    posts_out = posts[
        ["date", "subreddit", "title", "link", "score", "num_comments", "sent", "tickers", "topics"]
    ].copy()
    # ISO date strings
    posts_out["date"] = posts_out["date"].astype(str)

    # Explanations for top tickers (from last7 top list)
    explain = {}
    if not last_tg.empty:
        # Use the tickers we shortlisted for top table
        top_keys = [r["tickers"] for r in top_tick]
        for k in top_keys[:10]:
            try:
                explain[k] = _summarize_posts(posts, k)
            except Exception:
                explain[k] = {"key": k, "keywords": [], "samplePosts": [], "summary": ""}

    return {
        "posts": posts_out.to_dict(orient="records"),
        "topTickers": top_tick,
        "topTopics": top_topics,
        "tickerSeries": ticker_series.assign(date=ticker_series["date"].astype(str)).to_dict(orient="records"),
        "topicSeries": topic_series.assign(date=topic_series["date"].astype(str)).to_dict(orient="records"),
        "tickerMovers": ticker_movers,
        "topicMovers": topic_movers,
        "explanations": explain,
        "kpis": kpis,
    }
