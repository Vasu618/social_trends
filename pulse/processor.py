import asyncio
import os
import re
import time
from datetime import UTC, datetime

import psycopg
from aiokafka.errors import KafkaError

from pulse.collector import log
from pulse.db import connect, heartbeat, migrate
from pulse.stream import TOPIC, consumer, decode, prepare

COLUMNS = "id,record_id,kind,op,ts,received,source,seq,topic,part,off_k"
TOKEN = re.compile("[a-f0-9]{32}")
STRIP = re.compile(r"https?://\S+|\S*@\S+|\x00", re.IGNORECASE)
HOURS = max(1, int(os.getenv("RETENTION_HOURS", "2")))


def normalize(m, e):
    kind, op = e["kind"], e["op"]
    if kind not in ("post", "reply", "like", "repost", "follow") or op not in (
        "create",
        "update",
        "delete",
    ):
        raise ValueError("operation")
    for key in ("id", "record_id", "actor", "parent", "target"):
        if key in ("parent", "target") and e[key] is None:
            continue
        if not TOKEN.fullmatch(e[key]):
            raise ValueError("identifier")
    if e["source"] not in (
        "jetstream.us-east.bsky.network",
        "jetstream.us-west.bsky.network",
    ):
        raise ValueError("source")
    if type(e["seq"]) is not int or not 0 < e["seq"] < 2**63:
        raise ValueError("sequence")
    ts = datetime.fromisoformat(e["ts"])
    received = datetime.fromtimestamp(e["received_us"] / 1e6, UTC)
    if not ts.tzinfo or (ts - received).total_seconds() > 60:
        raise ValueError("timestamp")
    lang = e["lang"]
    lang = (
        lang.lower().split("-")[0]
        if lang and re.fullmatch(r"[a-zA-Z]{2,3}(-[a-zA-Z0-9]+)*", lang)
        else None
    )
    body = None
    if op == "delete":
        fields = (None,) * 5
    else:
        if kind != "post" and not e["target"]:
            raise ValueError("subject")
        if kind in ("reply", "post"):
            body = STRIP.sub(" ", e["text"]).strip()[:1500]
            body.encode()
        fields = e["actor"], e["target"], e["parent"], body, lang
    return (
        e["id"],
        e["record_id"],
        kind,
        op,
        ts.astimezone(UTC),
        received,
        e["source"],
        e["seq"],
        m.topic,
        m.partition,
        m.offset,
        *fields,
    )


def store(db, batch):
    valid, rejected = decode(batch)
    rows = []
    for m, e in valid:
        try:
            rows.append(normalize(m, e))
        except (ValueError, TypeError, OverflowError, KeyError, OSError):
            rejected.append((m, "invalid event fields"))
    with db.transaction():
        db.execute(
            """CREATE TEMP TABLE IF NOT EXISTS stage ON COMMIT DELETE ROWS AS
            SELECT """
            + COLUMNS
            + """,actor,target,parent,body,lang FROM events
            JOIN records USING(record_id) WITH NO DATA"""
        )
        with db.cursor().copy("COPY stage FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)
        # The record and its history are committed together, before Kafka offsets.
        result = db.execute(f"""WITH added AS (
            INSERT INTO events ({COLUMNS}) SELECT {COLUMNS} FROM stage
            ON CONFLICT DO NOTHING RETURNING id,n
        ), latest AS (
            SELECT DISTINCT ON (record_id) record_id,n,actor,target,parent,body,lang
            FROM added JOIN stage USING(id) ORDER BY record_id,ts DESC,seq DESC
        ), applied AS (
            INSERT INTO records SELECT * FROM latest
            ON CONFLICT(record_id) DO UPDATE SET version=excluded.version, actor=excluded.actor,
                target=excluded.target,parent=excluded.parent,body=excluded.body,lang=excluded.lang
            WHERE (SELECT (a.ts,a.seq) > (b.ts,b.seq) FROM events b, stage a
                   WHERE b.n=records.version AND a.record_id=excluded.record_id
                   ORDER BY a.ts DESC,a.seq DESC LIMIT 1)
        ) SELECT count(*) FROM added""").fetchone()[0]
        if rejected:
            db.cursor().executemany(
                "INSERT INTO rejected VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                [(m.topic, m.partition, m.offset, r) for m, r in rejected],
            )
            log("rejected", count=len(rejected))
        heartbeat(db, "processor", inserted=result, rejected=len(rejected))
    return result, len(rejected)


def prune(db):
    for table, field in [("events", "ts"), ("rejected", "noticed")]:
        while (
            db.execute(
                f"""DELETE FROM {table} WHERE ctid IN (SELECT ctid FROM {table}
                WHERE {field}<now() - %s * interval '1 hour' LIMIT 5000)""",
                (HOURS,),
            ).rowcount
            == 5000
        ):
            time.sleep(0.05)


async def run():
    migrate()
    while True:
        try:
            await prepare(TOPIC)
            last = total = 0
            with connect() as db:
                async with consumer() as client:
                    while True:
                        batch = await client.getmany(timeout_ms=500)
                        if batch:
                            count, _ = await asyncio.to_thread(store, db, batch)
                            await client.commit()
                            total += count
                        if time.monotonic() - last >= 60:
                            log("stored", inserted=total)
                            await asyncio.to_thread(prune, db)
                            last = time.monotonic()
        except (KafkaError, psycopg.OperationalError) as err:
            log("processor_retry", reason=type(err).__name__)
            await asyncio.sleep(3)


if __name__ == "__main__":
    asyncio.run(run())
