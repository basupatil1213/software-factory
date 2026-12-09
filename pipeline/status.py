"""The factory's status tables in Postgres (schema `factory`)."""
import os
from pathlib import Path

import psycopg

URL = os.environ.get("FACTORY_DATABASE_URL", "postgresql:///factory")


def connect() -> psycopg.Connection:
    return psycopg.connect(URL, autocommit=True)


def init() -> None:
    with connect() as c:
        c.execute((Path(__file__).parent / "status.sql").read_text())


def log_run(**row) -> int:
    cols = ", ".join(row)
    vals = ", ".join(f"%({k})s" for k in row)
    with connect() as c:
        return c.execute(f"INSERT INTO factory.runs ({cols}) VALUES ({vals}) RETURNING id", row).fetchone()[0]
