import json
import os
import sqlite3
import hashlib
import secrets
from datetime import datetime, timedelta

import requests
from dotenv import load_dotenv

load_dotenv()

API = "https://serpapi.com/search.json"
DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "newsapp.db")


def now():
    return datetime.now().isoformat(timespec="seconds")


def db():
    con = sqlite3.connect(DB)
    con.executescript("""
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE,
        password_hash TEXT NOT NULL, created_at TEXT);
    CREATE TABLE IF NOT EXISTS bookmarks(id INTEGER PRIMARY KEY, title TEXT,
        link TEXT UNIQUE, source TEXT, saved_at TEXT);
    CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, kind TEXT,
        query TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS cache(key TEXT PRIMARY KEY, json TEXT, at TEXT);
    CREATE TABLE IF NOT EXISTS checks(id INTEGER PRIMARY KEY, headline TEXT,
        domain TEXT, verdict TEXT, top_score REAL, top_link TEXT, flags TEXT, at TEXT);
    """)
    bookmark_columns = {row[1] for row in con.execute("PRAGMA table_info(bookmarks)")}
    if "user_id" not in bookmark_columns:
        con.execute("DROP TABLE IF EXISTS bookmarks_migrated")
        con.execute("""CREATE TABLE bookmarks_migrated(
            id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, title TEXT,
            link TEXT, source TEXT, saved_at TEXT,
            UNIQUE(user_id, link)
        )""")
        rows = con.execute("SELECT id, title, link, source, saved_at FROM bookmarks").fetchall()
        con.executemany(
            "INSERT OR IGNORE INTO bookmarks_migrated"
            "(id, user_id, title, link, source, saved_at) VALUES (?,?,?,?,?,?)",
            [(row[0], 1, row[1], row[2], row[3], row[4]) for row in rows],
        )
        con.execute("DROP TABLE bookmarks")
        con.execute("ALTER TABLE bookmarks_migrated RENAME TO bookmarks")

    for table in ("history", "checks"):
        columns = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        if "user_id" not in columns:
            con.execute(f"ALTER TABLE {table} ADD COLUMN user_id INTEGER")
            con.execute(f"UPDATE {table} SET user_id = 1 WHERE user_id IS NULL")
    con.commit()
    return con


def password_hash(password):
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                 salt.encode("ascii"), 120_000)
    return f"pbkdf2_sha256$120000${salt}${digest.hex()}"


def verify_password(password, encoded):
    try:
        algorithm, iterations, salt, expected = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"),
                                     salt.encode("ascii"), int(iterations))
        return secrets.compare_digest(digest.hex(), expected)
    except (AttributeError, ValueError):
        return False


def create_user(con, username, password):
    username = username.strip().lower()
    if len(username) < 3:
        return None, "Username must be at least 3 characters."
    if len(password) < 6:
        return None, "Password must be at least 6 characters."
    try:
        cursor = con.execute(
            "INSERT INTO users(username, password_hash, created_at) VALUES (?,?,?)",
            (username, password_hash(password), now()),
        )
        con.commit()
        user_id = cursor.lastrowid
    except sqlite3.IntegrityError:
        return None, "That username is already taken."
    stored = con.execute(
        "SELECT id, username, password_hash FROM users WHERE id=?",
        (user_id,),
    ).fetchone()
    if not stored or not verify_password(password, stored[2]):
        return None, "Account could not be saved. Please try again."
    return (stored[0], stored[1]), ""


def authenticate_user(con, username, password):
    username = username.strip().lower()
    row = con.execute(
        "SELECT id, username, password_hash FROM users WHERE lower(username)=?",
        (username,),
    ).fetchone()
    if not row:
        return None, "Username not found."
    if not verify_password(password, row[2]):
        return None, "Incorrect password."
    return (row[0], row[1]), ""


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


def log(con, kind, query, user_id=None):
    con.execute(
        "INSERT INTO history(kind, query, at, user_id) VALUES (?,?,?,?)",
        (kind, query, now(), user_id),
    )
    con.commit()