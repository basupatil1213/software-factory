# Todo API

A small HTTP API for a todo list. Standard library only: `http.server` and `sqlite3`.

- `GET /todos` lists todos.
- `POST /todos` with `{"title": "..."}` adds one.
- `POST /todos/<id>/done` marks one done.

Run: `uv run python -m todo.server` (port 8000). Test: `uv run pytest`.
