"""SQLite storage for StudyTok — lightweight, local-first, no server needed."""
import sqlite3
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "studytok.db"
UPLOAD_DIR = DATA_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)


def get_conn():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_conn()
    c = conn.cursor()
    c.executescript("""
    CREATE TABLE IF NOT EXISTS units (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        description TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS documents (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
        filename TEXT NOT NULL,
        filepath TEXT NOT NULL,
        size INTEGER DEFAULT 0,
        pages INTEGER DEFAULT 0,
        char_count INTEGER DEFAULT 0,
        extracted_text TEXT DEFAULT '',
        uploaded_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS document_pages (
        document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
        page_number INTEGER NOT NULL,
        text TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(document_id, page_number)
    );

    CREATE TABLE IF NOT EXISTS cards (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
        type TEXT NOT NULL DEFAULT 'key_point',
        front TEXT NOT NULL,
        concept TEXT DEFAULT '',
        back TEXT DEFAULT '',
        extra TEXT DEFAULT '',
        hook TEXT DEFAULT '',
        prediction TEXT DEFAULT 'null',
        visual TEXT DEFAULT '{}',
        scene TEXT DEFAULT '[]',
        order_index INTEGER DEFAULT 0,
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS history_progress (
        unit_id INTEGER PRIMARY KEY REFERENCES units(id) ON DELETE CASCADE,
        last_viewed_id INTEGER
    );
    CREATE TABLE IF NOT EXISTS feed_generation (
        unit_id INTEGER PRIMARY KEY REFERENCES units(id) ON DELETE CASCADE,
        next_page INTEGER NOT NULL DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS quizzes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
        type TEXT NOT NULL DEFAULT 'mcq',
        question TEXT NOT NULL,
        options TEXT DEFAULT '[]',
        correct_answer TEXT DEFAULT '',
        explanation TEXT DEFAULT '',
        order_index INTEGER DEFAULT 0
    );

    CREATE TABLE IF NOT EXISTS answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question_id INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
        user_answer TEXT DEFAULT '',
        is_correct INTEGER DEFAULT 0,
        score INTEGER DEFAULT 0,
        feedback TEXT DEFAULT '',
        graded_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS gemini_keys (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        label TEXT DEFAULT '',
        api_key TEXT NOT NULL,
        status TEXT DEFAULT 'active',
        usage_count INTEGER DEFAULT 0,
        last_used_at TEXT,
        last_error TEXT DEFAULT '',
        created_at TEXT DEFAULT (datetime('now'))
    );

    CREATE TABLE IF NOT EXISTS bookmarks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        unit_id INTEGER NOT NULL REFERENCES units(id) ON DELETE CASCADE,
        type TEXT NOT NULL,
        front TEXT NOT NULL,
        back TEXT NOT NULL DEFAULT '',
        extra TEXT NOT NULL DEFAULT '',
        hook TEXT NOT NULL DEFAULT '',
        prediction TEXT NOT NULL DEFAULT 'null',
        visual TEXT NOT NULL DEFAULT '{}',
        scene TEXT NOT NULL DEFAULT '[]',
        saved_at TEXT DEFAULT (datetime('now')),
        UNIQUE(unit_id, front, back)
    );
    CREATE INDEX IF NOT EXISTS idx_bookmarks_unit ON bookmarks(unit_id);

    CREATE TABLE IF NOT EXISTS settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """)
    # Upgrade installations created before animated cards, preserving saved cards.
    columns = {row[1] for row in c.execute("PRAGMA table_info(cards)")}
    if "visual" not in columns:
        c.execute("ALTER TABLE cards ADD COLUMN visual TEXT DEFAULT '{}'")
    if "scene" not in columns:
        c.execute("ALTER TABLE cards ADD COLUMN scene TEXT DEFAULT '[]'")
    if "hook" not in columns:
        c.execute("ALTER TABLE cards ADD COLUMN hook TEXT DEFAULT ''")
    if "prediction" not in columns:
        c.execute("ALTER TABLE cards ADD COLUMN prediction TEXT DEFAULT 'null'")
    if "concept" not in columns:
        c.execute("ALTER TABLE cards ADD COLUMN concept TEXT DEFAULT ''")
    bookmark_columns = {row[1] for row in c.execute("PRAGMA table_info(bookmarks)")}
    if "hook" not in bookmark_columns:
        c.execute("ALTER TABLE bookmarks ADD COLUMN hook TEXT DEFAULT ''")
    if "prediction" not in bookmark_columns:
        c.execute("ALTER TABLE bookmarks ADD COLUMN prediction TEXT DEFAULT 'null'")
    # Default settings
    defaults = {
        "model": "gemini-2.5-flash",
        "auto_rotate": "true",
    }
    for k, v in defaults.items():
        c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES(?, ?)", (k, v))
    conn.commit()
    conn.close()


def get_setting(key, default=""):
    conn = get_conn()
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else default


def set_setting(key, value):
    conn = get_conn()
    conn.execute(
        "INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, str(value)),
    )
    conn.commit()
    conn.close()
