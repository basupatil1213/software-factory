"""Todo storage in SQLite."""
import sqlite3


def connect(path: str = ":memory:") -> sqlite3.Connection:
    db = sqlite3.connect(path, check_same_thread=False)
    db.row_factory = sqlite3.Row
    db.execute("CREATE TABLE IF NOT EXISTS todos (id INTEGER PRIMARY KEY, title TEXT NOT NULL, done INTEGER NOT NULL DEFAULT 0)")
    return db


def add(db: sqlite3.Connection, title: str) -> dict:
    title = title.strip()
    if not title:
        raise ValueError("title is required")
    cur = db.execute("INSERT INTO todos (title) VALUES (?)", (title,))
    db.commit()
    return get(db, cur.lastrowid)


def get(db: sqlite3.Connection, todo_id: int) -> dict | None:
    row = db.execute("SELECT id, title, done FROM todos WHERE id = ?", (todo_id,)).fetchone()
    return {"id": row["id"], "title": row["title"], "done": bool(row["done"])} if row else None


def all_todos(db: sqlite3.Connection) -> list[dict]:
    return [get(db, r["id"]) for r in db.execute("SELECT id FROM todos ORDER BY id")]


def mark_done(db: sqlite3.Connection, todo_id: int) -> dict | None:
    db.execute("UPDATE todos SET done = 1 WHERE id = ?", (todo_id,))
    db.commit()
    return get(db, todo_id)
