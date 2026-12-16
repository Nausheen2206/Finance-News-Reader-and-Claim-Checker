import json
import os
import sqlite3
from datetime import datetime, timedelta

import requests
from dotenv import load_dotenv

load_dotenv()

API = "https://serpapi.com/search.json"
DB = "newsapp.db"


def now():
    return datetime.now().isoformat(timespec="seconds")


def db():
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS bookmarks(id INTEGER PRIMARY KEY, title TEXT,
        link TEXT UNIQUE, source TEXT, saved_at TEXT);
    CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, kind TEXT,
        query TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, json TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS checks(id INTEGER PRIMARY KEY, headline TEXT,
        domain TEXT, verdict TEXT, top_score REAL, top_link TEXT, flags TEXT, at TEXT);
    """)
    return con


def serp(con, params, max_age_h=6):
    """SerpAPI call cached in SQLite. News goes stale fast, so entries expire."""
    key = json.dumps(params, sort_keys=True)  # API key is not part of the cache key
    row = con.execute("SELECT json, at FROM cache WHERE key=?", (key,)).fetchone()
    if row and datetime.fromisoformat(row[1]) > datetime.now() - timedelta(hours=max_age_h):
        return json.loads(row[0])
    api_key = os.environ.get("SERPAPI_KEY")
    if not api_key:
        raise SystemExit("Set SERPAPI_KEY first.")
    r = requests.get(API, params={**params, "api_key": api_key}, timeout=30)
    r.raise_for_status()
    data = r.json()
    con.execute("INSERT OR REPLACE INTO cache VALUES (?,?,?)", (key, json.dumps(data), now()))
    con.commit()
    return data


def log(con, kind, query):
    con.execute("INSERT INTO history(kind, query, at) VALUES (?,?,?)", (kind, query, now()))
    con.commit()