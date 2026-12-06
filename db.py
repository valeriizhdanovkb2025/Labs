import os
import sqlite3
from contextlib import closing
from pathlib import Path

DB_PATH = Path(os.environ.get("ITEMS_DB", "data/data.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def query(sql, params=()):
    with closing(get_conn()) as conn:
        return [dict(row) for row in conn.execute(sql, params).fetchall()]


def execute(sql, params=()):
    with closing(get_conn()) as conn:
        cur = conn.execute(sql, params)
        conn.commit()
        return cur.lastrowid, cur.rowcount


def init_db():
    with closing(get_conn()) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                type TEXT,
                year INTEGER,
                price REAL,
                purpose TEXT,
                isTypical INTEGER,
                owner TEXT NOT NULL
            )
            """
        )
        count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        if count == 0:
            conn.executemany(
                "INSERT INTO items "
                "(title, type, year, price, purpose, isTypical, owner) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    ("Глечик", "Майоліка", 2024, 450, "побутове", 1, "system"),
                    ("Ваза", "Теракота", 2025, 1200, "декоративне", 0, "system"),
                    (
                        "Високовольтний ізолятор",
                        "Технічна кераміка",
                        2026,
                        850,
                        "технічне",
                        1,
                        "system",
                    ),
                ],
            )
        conn.commit()