import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parent.parent


def connect(**kwargs):
    return psycopg.connect(
        host=os.getenv("PGHOST", "127.0.0.1"),
        port=int(os.getenv("PGPORT", "15439")),
        user="trends",
        password=os.environ["POSTGRES_PASSWORD"],
        dbname="trends",
        options="-c timezone=UTC",
        autocommit=True,
        **kwargs,
    )


def heartbeat(db, name, **detail):
    db.execute(
        """INSERT INTO pipeline(service,detail) VALUES (%s,%s)
        ON CONFLICT(service) DO UPDATE SET updated=clock_timestamp(), detail=excluded.detail""",
        (name, Jsonb(detail)),
    )


def migrate():
    with connect() as db, db.transaction():
        db.execute("SELECT pg_advisory_xact_lock(24888)")
        db.execute("CREATE TABLE IF NOT EXISTS migrations (name text PRIMARY KEY)")
        for file in sorted((ROOT / "migrations").glob("*.sql")):
            if db.execute(
                "SELECT 1 FROM migrations WHERE name=%s", (file.name,)
            ).fetchone():
                continue
            db.execute(file.read_text())
            db.execute("INSERT INTO migrations VALUES (%s)", (file.name,))
            print("applied", file.name, flush=True)


if __name__ == "__main__":
    migrate()
