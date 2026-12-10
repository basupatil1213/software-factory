"""The factory's status tables in Postgres (schema `factory`)."""
import os
import re
import socket
from contextlib import contextmanager
from pathlib import Path

import psycopg

URL = os.environ.get("FACTORY_DATABASE_URL", "postgresql:///factory")


def use(url: str | None) -> None:
    """The status database: FACTORY_DATABASE_URL wins, then the config's team.database, then the local one."""
    global URL
    URL = os.environ.get("FACTORY_DATABASE_URL") or url or URL  # read now: the project's .env may have set it


def shown(url: str | None = None) -> str:
    """The database URL without its password, for printing."""
    return re.sub(r"(//[^/:@]+):[^/@]*@", r"\1:***@", url or URL)


_conn: dict = {}  # one open connection per database, reused: a team database far away takes seconds to connect


@contextmanager
def connect():
    """`with connect() as c`: the open connection, reconnecting after a network drop.
    psycopg serialises calls from several threads on one connection."""
    c = _conn.get(URL)
    if c is None or c.closed or c.broken:
        c = _conn[URL] = psycopg.connect(URL, autocommit=True)
    yield c


def init() -> None:
    with connect() as c:
        c.execute((Path(__file__).parent / "status.sql").read_text())


def log_run(**row) -> int:
    cols = ", ".join(row)
    vals = ", ".join(f"%({k})s" for k in row)
    with connect() as c:
        return c.execute(f"INSERT INTO factory.runs ({cols}) VALUES ({vals}) RETURNING id", row).fetchone()[0]


def init_knowledge(url: str, home: Path) -> str:
    """Create the App Knowledge database with pgvector and a project-local gbrain on it."""
    import subprocess
    from urllib.parse import urlparse

    db = urlparse(url).path.lstrip("/")
    admin = url.rsplit("/", 1)[0] + "/postgres"
    with psycopg.connect(admin, autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname=%s", (db,)).fetchone():
            c.execute(f'CREATE DATABASE "{db}"')
    with psycopg.connect(url, autocommit=True) as c:
        c.execute("CREATE EXTENSION IF NOT EXISTS vector")
    if (home / ".gbrain" / "config.json").exists():
        return "exists"
    home.mkdir(parents=True, exist_ok=True)
    # ponytail: keyword search only; semantic search needs an embedding provider key.
    subprocess.run(["gbrain", "init", "--url", url, "--no-embedding", "--non-interactive", "--db-only"],
                   env=os.environ | {"GBRAIN_HOME": str(home)}, check=True, capture_output=True)
    return "created"


def remember(email: str, name: str | None, github: str | None = None) -> None:
    """Who a git email belongs to; a missing GitHub login keeps the one already known."""
    with connect() as c:
        c.execute("""INSERT INTO factory.people (email, name, github) VALUES (%s, %s, %s)
                     ON CONFLICT (email) DO UPDATE SET name = coalesce(excluded.name, people.name),
                     github = coalesce(excluded.github, people.github), seen_at = now()""", (email, name, github))


def create_item(item_id: str, type_: str, title: str, stage: str, issue: int | None = None,
                owner: str | None = None, project: str | None = None) -> bool:
    """False if another item already has this issue (two syncs at once)."""
    with connect() as c:
        # The process and machine from the first moment: a row that is running with no pid looks dead.
        return c.execute("INSERT INTO factory.items (id, type, title, stage, issue, owner, project, pid, host) "
                         "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                         (item_id, type_, title, stage, issue, owner, project, os.getpid(),
                          socket.gethostname())).rowcount == 1


@contextmanager
def sync_lock():
    """Yields False when another `factory sync` holds the lock."""
    with connect() as c:
        got = c.execute("SELECT pg_try_advisory_lock(hashtext('factory.sync'))").fetchone()[0]
        try:
            yield got
        finally:
            if got:
                c.execute("SELECT pg_advisory_unlock(hashtext('factory.sync'))")


def update_item(item_id: str, **fields) -> None:
    sets = ", ".join(f"{k} = %({k})s" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE factory.items SET {sets} WHERE id = %(id)s", fields | {"id": item_id})


def handoff(item_id: str, from_agent: str, to_agent: str, verdict: str | None, file: str | None,
            summary: str | None = None) -> int:
    with connect() as c:
        return c.execute("INSERT INTO factory.handoffs (item_id, from_agent, to_agent, verdict, file, summary) "
                         "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                         (item_id, from_agent, to_agent, verdict, file, summary)).fetchone()[0]


def set_comment(handoff_id: int, comment_id: int) -> None:
    with connect() as c:
        c.execute("UPDATE factory.handoffs SET comment_id = %s WHERE id = %s", (comment_id, handoff_id))


def item(item_id: str) -> dict:
    with connect() as c:
        cur = c.execute("SELECT * FROM factory.items WHERE id = %s", (item_id,))
        return dict(zip([d.name for d in cur.description], cur.fetchone()))


def known_issues() -> set[int]:
    with connect() as c:
        return {r[0] for r in c.execute("SELECT issue FROM factory.items WHERE issue IS NOT NULL")}


def rated_handoffs() -> list[tuple[int, int]]:
    """(handoff id, comment id) for every handoff posted to the board."""
    with connect() as c:
        return c.execute("SELECT id, comment_id FROM factory.handoffs WHERE comment_id IS NOT NULL").fetchall()


def add_feedback(handoff_id: int, rating: int, signal: str, note: str | None = None) -> bool:
    """Record one rating once; returns False if it was already recorded."""
    with connect() as c:
        return c.execute("INSERT INTO factory.feedback (handoff_id, rating, note, signal) VALUES (%s, %s, %s, %s) "
                         "ON CONFLICT (handoff_id, signal) DO NOTHING", (handoff_id, rating, note, signal)).rowcount == 1


def items() -> list[tuple]:
    with connect() as c:
        return c.execute("""
            SELECT i.id, i.type, i.stage, i.state, i.rounds, coalesce(sum(r.cost_usd), 0), i.title, i.question
            FROM factory.items i LEFT JOIN factory.runs r ON r.item_id = i.id
            GROUP BY i.id ORDER BY i.created_at""").fetchall()


def waiting_on_board() -> list[tuple[str, int, int | None]]:
    """(item, issue, last /answer comment used) for waiting items that have a card."""
    with connect() as c:
        return c.execute("SELECT id, issue, answered_comment FROM factory.items "
                         "WHERE state = 'waiting' AND issue IS NOT NULL").fetchall()


INTERRUPTED = "The run stopped part way (the laptop slept or shut down, or the process ended). Resume carries it on."


def mark_interrupted() -> list[str]:
    """Running items whose process is gone become interrupted. Returns their ids."""
    def alive(pid):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    # Only this machine's items: on a shared database a teammate's pid means nothing here.
    with connect() as c:
        rows = c.execute("SELECT id, pid FROM factory.items WHERE state = 'running' AND (host = %s OR host IS NULL)",
                         (socket.gethostname(),)).fetchall()
        dead = [i for i, pid in rows if not (pid and alive(pid))]
        for i in dead:
            c.execute("UPDATE factory.items SET state = 'interrupted', question = %s WHERE id = %s", (INTERRUPTED, i))
    return dead


def interrupted() -> list[str]:
    with connect() as c:
        return [r[0] for r in c.execute("SELECT id FROM factory.items WHERE state = 'interrupted' ORDER BY created_at")]


def team(project: str, open_only: bool = True) -> list[dict]:
    """Everyone's items in this project, newest first, each with its last few handoff summaries."""
    with connect() as c:
        cur = c.execute(f"""SELECT id, owner, title, stage, state, question, type, created_at FROM factory.items
                            WHERE project = %s {"AND state NOT IN ('done', 'failed', 'stopped')" if open_only else ""}
                            ORDER BY created_at DESC LIMIT 100""", (project,))
        rows = [dict(zip([d.name for d in cur.description], r)) for r in cur.fetchall()]
        for r in rows:
            r["recent"] = c.execute("""SELECT from_agent, verdict, summary, created_at FROM factory.handoffs
                                       WHERE item_id = %s ORDER BY id DESC LIMIT 3""", (r["id"],)).fetchall()
    return rows


def team_text(project: str, open_only: bool = True, skip: str | None = None) -> str:
    """The team's work as plain lines, for people and for agents."""
    lines = []
    for r in team(project, open_only):
        if r["id"] == skip:
            continue
        lines.append(f"- {r['title']} | {r['owner'] or 'unknown'} | {r['stage']}, {r['state']} | item {r['id']}")
        if r["question"]:  # a security item's question describes the hole
            lines.append("    waiting on its owner" if r["type"] == "security" else f"    waiting on: {r['question'][:200]}")
        for agent, verdict, summary, at in r["recent"]:
            lines.append(f"    {at:%Y-%m-%d %H:%M} {agent}{f' ({verdict})' if verdict else ''}: {(summary or '')[:200]}")
    return "\n".join(lines) or "Nothing in flight."
