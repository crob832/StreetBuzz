import os
import sqlite3
import datetime as dt
from typing import Iterable, Tuple, Optional

import pandas as pd


DEFAULT_DB = os.getenv("PULSE_DB_PATH", os.path.join("data", "pulse.db"))


def ensure_dirs(path: str):
    d = os.path.dirname(path)
    if d and not os.path.exists(d):
        os.makedirs(d, exist_ok=True)


def get_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB
    ensure_dirs(path)
    conn = sqlite3.connect(path, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def init_db(db_path: Optional[str] = None):
    conn = get_conn(db_path)
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS posts (
            link TEXT PRIMARY KEY,
            date TEXT,
            subreddit TEXT,
            title TEXT,
            score INTEGER,
            num_comments INTEGER,
            selftext TEXT,
            sent REAL
        );

        CREATE TABLE IF NOT EXISTS daily_ticker (
            ticker TEXT,
            date TEXT,
            posts INTEGER,
            engagement REAL,
            comments INTEGER,
            sent REAL,
            buzz REAL,
            PRIMARY KEY (ticker, date)
        );

        CREATE TABLE IF NOT EXISTS daily_topic (
            topic TEXT,
            date TEXT,
            posts INTEGER,
            engagement REAL,
            comments INTEGER,
            sent REAL,
            buzz REAL,
            PRIMARY KEY (topic, date)
        );
        """
    )
    conn.commit()
    conn.close()


def upsert_posts(df: pd.DataFrame, db_path: Optional[str] = None):
    if df is None or df.empty:
        return
    cols = ["link", "date", "subreddit", "title", "score", "num_comments", "selftext", "sent"]
    tmp = df.reindex(columns=cols)
    conn = get_conn(db_path)
    with conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO posts (link, date, subreddit, title, score, num_comments, selftext, sent)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    str(r["link"]),
                    str(r["date"]),
                    str(r["subreddit"]),
                    str(r["title"]),
                    int(r.get("score", 0) or 0),
                    int(r.get("num_comments", 0) or 0),
                    str(r.get("selftext", "") or ""),
                    float(r.get("sent", 0.0) or 0.0),
                )
                for _, r in tmp.fillna("").iterrows()
            ],
        )
    conn.close()


def upsert_daily(df: pd.DataFrame, table: str, key_col: str, db_path: Optional[str] = None):
    if df is None or df.empty:
        return
    cols = [key_col, "date", "posts", "engagement", "comments", "sent", "buzz"]
    tmp = df.reindex(columns=cols)
    conn = get_conn(db_path)
    with conn:
        conn.executemany(
            f"""
            INSERT OR REPLACE INTO {table} ({key_col if table=='daily_ticker' else 'topic'}, date, posts, engagement, comments, sent, buzz)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    str(r[key_col]),
                    str(r["date"]),
                    int(r.get("posts", 0) or 0),
                    float(r.get("engagement", 0.0) or 0.0),
                    int(r.get("comments", 0) or 0),
                    float(r.get("sent", 0.0) or 0.0),
                    float(r.get("buzz", 0.0) or 0.0),
                )
                for _, r in tmp.fillna(0).iterrows()
            ],
        )
    conn.close()


def load_recent_daily(table: str, days: int = 7, db_path: Optional[str] = None) -> pd.DataFrame:
    conn = get_conn(db_path)
    try:
        since = (dt.date.today() - dt.timedelta(days=days)).isoformat()
        df = pd.read_sql_query(
            f"SELECT * FROM {table} WHERE date >= ?",
            conn,
            params=(since,),
        )
        return df
    except Exception:
        return pd.DataFrame()
    finally:
        conn.close()

