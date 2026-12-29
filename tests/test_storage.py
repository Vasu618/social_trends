import asyncio
from types import SimpleNamespace

import pytest

from pulse.db import connect, migrate
from pulse.processor import normalize, store
from pulse.stream import consumer, decode


def test_invalid_unit():
    with pytest.raises(ValueError):
        normalize(None, {"kind": "invalid", "op": "create"})


def test_quarantine_unit():
    m = SimpleNamespace(value=b"invalid", topic="unit", partition=0, offset=1)
    with connect() as db, db.transaction(force_rollback=True):
        assert store(db, {0: [m]}) == (0, 1)
        assert (
            db.execute("SELECT count(*) FROM rejected WHERE topic='unit'").fetchone()[0]
            == 1
        )


async def sample():
    async with consumer(group=None) as client:
        return await client.getmany(timeout_ms=10000, max_records=250)


def test_database_live():
    migrate()
    batch = asyncio.run(sample())
    valid, bad = decode(batch)
    assert len(valid) and not bad
    with connect() as db, db.transaction(force_rollback=True):
        first = store(db, batch)
        assert store(db, batch) == (0, 0)
        assert db.execute(
            "SELECT count(*) FROM events WHERE id=ANY(%s)",
            ([e["id"] for m, e in valid],),
        ).fetchone()[0] == len(valid)
        assert not db.execute("""SELECT 1 FROM records r JOIN events e ON e.n=r.version
           WHERE (e.op='delete' AND (actor IS NOT NULL OR body IS NOT NULL))
              OR e.record_id<>r.record_id LIMIT 1""").fetchone()
        print("Replay verified", len(valid), "events, new rows on first pass", first[0])
        for row in db.execute("""SELECT kind,op,count(*),min(ts),max(ts) FROM events
                GROUP BY 1,2 ORDER BY 1,2"""):
            print(*row)
        print(
            "Trace",
            *db.execute("""SELECT source,seq,topic,part,off_k,ts FROM events
                           ORDER BY n DESC LIMIT 1""").fetchone(),
        )
