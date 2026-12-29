import asyncio
import os
import time

import httpx

from pulse.db import connect
from pulse.stream import consumer, decode


async def read_tip():
    async with consumer(group=None) as client:
        await client.getmany(timeout_ms=5000)
        await client.seek_to_end()
        batch = await client.getmany(timeout_ms=10000)
        rows, invalid = decode(batch)
        assert rows and not invalid
        return rows[-1]


def test_trace_to_api():
    m, e = asyncio.run(read_tip())
    with connect() as db:
        for _ in range(30):
            row = db.execute(
                """SELECT seq,ts,kind,id FROM events
                   WHERE (topic,part,off_k)=(%s,%s,%s)""",
                (m.topic, m.partition, m.offset),
            ).fetchone()
            if row:
                break
            time.sleep(0.5)
        assert row and (row[0], row[2], row[3]) == (e["seq"], e["kind"], e["id"])
        url = os.getenv("TEST_API", "http://127.0.0.1:18081")
        for _ in range(15):
            snap = (
                httpx.get(url + "/api/overview", timeout=30).raise_for_status().json()
            )
            check = db.execute(
                """SELECT count(*),count(*) FILTER(WHERE id=%s) FROM events
               WHERE ts>=%s AND ts<%s AND n<=%s""",
                (e["id"], snap["start"], snap["end"], snap["watermark"]),
            ).fetchone()
            if check == (snap["total"], 1):
                print(
                    "Jetstream sequence",
                    row[0],
                    "Kafka",
                    m.partition,
                    m.offset,
                    "PostgreSQL and API count",
                    check[0],
                )
                return
            time.sleep(1)
        raise AssertionError("No matching complete API interval")


def test_database_consistency():
    with connect() as db:
        mismatch = db.execute("""SELECT count(*) FROM records r JOIN events e ON r.version=e.n
          WHERE e.record_id<>r.record_id OR (e.op='delete')<>(r.actor IS NULL)""").fetchone()[
            0
        ]
        assert mismatch == 0
        assert (
            db.execute("""SELECT count(*) FROM activity WHERE volume<>
                  (posts+likes+replies+reposts+follows)""").fetchone()[0]
            == 0
        )
        assert not db.execute("""SELECT 1 FROM language_features f LEFT JOIN records r USING(version)
                                 WHERE r.version IS NULL LIMIT 1""").fetchone()
        print("Version, deletion, feature and activity consistency checks passed")
