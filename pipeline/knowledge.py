"""App Knowledge's store, chosen per project in factory.yaml under knowledge.store:

- files (default): one markdown page per file in a folder of the project. No setup; commit it to share it.
- postgres: a table in any Postgres database you name, with full-text search. No extensions needed.
- gbrain: the gbrain server, with its own database (pgvector); see docs/setup.md.

Agents see the same tools whatever the store: search, get_page and, for App Knowledge only, put_page."""
import re
from pathlib import Path

import psycopg
from claude_agent_sdk import create_sdk_mcp_server, tool

STORES = ("files", "postgres", "gbrain")
SLUG = re.compile(r"[a-z0-9][a-z0-9._-]*(/[a-z0-9][a-z0-9._-]*)*")


def check_slug(slug: str) -> str:
    slug = slug.strip().lower().removesuffix(".md")
    if not SLUG.fullmatch(slug):
        raise ValueError(f"bad page name {slug!r}: lowercase words, digits, - _ . and / only, like areas/payments")
    return slug


class Files:
    def __init__(self, root: Path):
        self.root = root

    def init(self) -> str:
        created = not self.root.exists()
        self.root.mkdir(parents=True, exist_ok=True)
        return "created" if created else "exists"

    def search(self, query: str, limit: int = 10) -> list[dict]:
        # ponytail: word counting over every page; fine to a few thousand pages, use postgres beyond that.
        words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 1]
        hits = []
        for p in self.root.rglob("*.md"):
            text = p.read_text(errors="replace")
            score = sum(text.lower().count(w) for w in words)
            if score:
                hits.append((score, p, text))
        hits.sort(key=lambda h: -h[0])
        return [{"page": str(p.relative_to(self.root).with_suffix("")), "snippet": _snippet(t, words)}
                for _, p, t in hits[:limit]]

    def read(self, slug: str) -> str | None:
        p = self.root / f"{check_slug(slug)}.md"
        return p.read_text() if p.exists() else None

    def write(self, slug: str, body: str) -> None:
        p = self.root / f"{check_slug(slug)}.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)


class Postgres:
    def __init__(self, url: str):
        self.url = url

    def _c(self):
        return psycopg.connect(self.url, autocommit=True)

    def init(self) -> str:
        with self._c() as c:
            had = c.execute("SELECT to_regclass('knowledge.pages')").fetchone()[0]
            c.execute("CREATE SCHEMA IF NOT EXISTS knowledge")
            c.execute("""CREATE TABLE IF NOT EXISTS knowledge.pages (
                slug text PRIMARY KEY, body text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
                tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', slug || ' ' || body)) STORED)""")
            c.execute("CREATE INDEX IF NOT EXISTS pages_tsv ON knowledge.pages USING gin (tsv)")
        return "exists" if had else "created"

    def search(self, query: str, limit: int = 10) -> list[dict]:
        words = [w for w in re.findall(r"\w+", query.lower()) if len(w) > 1]
        with self._c() as c:
            rows = c.execute("""SELECT slug, body FROM knowledge.pages, websearch_to_tsquery('english', %s) q
                                WHERE tsv @@ q ORDER BY ts_rank(tsv, q) DESC LIMIT %s""", (query, limit)).fetchall()
            if not rows:  # all words at once found nothing: any of them
                rows = c.execute("""SELECT slug, body FROM knowledge.pages, to_tsquery('english', %s) q
                                    WHERE tsv @@ q ORDER BY ts_rank(tsv, q) DESC LIMIT %s""",
                                 (" | ".join(words) or "''", limit)).fetchall()
        return [{"page": s, "snippet": _snippet(b, words)} for s, b in rows]

    def read(self, slug: str) -> str | None:
        with self._c() as c:
            row = c.execute("SELECT body FROM knowledge.pages WHERE slug = %s", (check_slug(slug),)).fetchone()
        return row[0] if row else None

    def write(self, slug: str, body: str) -> None:
        with self._c() as c:
            c.execute("""INSERT INTO knowledge.pages (slug, body) VALUES (%s, %s)
                         ON CONFLICT (slug) DO UPDATE SET body = excluded.body, updated_at = now()""",
                      (check_slug(slug), body))


def _snippet(text: str, words: list[str], width: int = 240) -> str:
    low = text.lower()
    at = min((i for w in words if (i := low.find(w)) >= 0), default=0)
    start = max(0, at - width // 3)
    return ("…" if start else "") + " ".join(text[start:start + width].split())


def open_store(cfg) -> Files | Postgres | None:
    """The project's store; None for gbrain, which runs as its own server."""
    if cfg.knowledge_store == "files":
        return Files(cfg.knowledge_path)
    if cfg.knowledge_store == "postgres":
        return Postgres(cfg.knowledge_url)
    return None


def server(store, write: bool):
    """The store as tools an agent can call. Only App Knowledge gets put_page."""
    @tool("search", "Search the knowledge store. Returns matching page names with a snippet.",
          {"query": str})
    async def search(args):
        hits = store.search(args["query"])
        text = "\n".join(f"- {h['page']}: {h['snippet']}" for h in hits) or "No pages match."
        return {"content": [{"type": "text", "text": text}]}

    @tool("get_page", "Read one knowledge page by its name, like areas/payments.", {"page": str})
    async def get_page(args):
        try:
            body = store.read(args["page"])
        except ValueError as e:
            return {"content": [{"type": "text", "text": str(e)}], "is_error": True}
        return {"content": [{"type": "text", "text": body if body is not None else "No such page."}]}

    @tool("put_page", "Create or replace one knowledge page. Every fact in it must cite its source.",
          {"page": str, "content": str})
    async def put_page(args):
        try:
            store.write(args["page"], args["content"])
        except ValueError as e:
            return {"content": [{"type": "text", "text": str(e)}], "is_error": True}
        return {"content": [{"type": "text", "text": f"Saved {check_slug(args['page'])}."}]}

    return create_sdk_mcp_server("knowledge", tools=[search, get_page] + ([put_page] if write else []))
