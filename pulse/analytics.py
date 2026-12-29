import time

import numpy as np

from pulse.collector import log
from pulse.db import connect, heartbeat, migrate
from pulse.nlp import Sentiment, terms

BIN = "date_bin('5 seconds',ts,'2000-01-01'::timestamptz)"


def rollup(db):
    # Leave the current and two preceding buckets open for partition skew.
    db.execute(f"""INSERT INTO activity
        SELECT {BIN}, count(*), count(*) FILTER(WHERE kind='post'),
          count(*) FILTER(WHERE kind='like'), count(*) FILTER(WHERE kind='reply'),
          count(*) FILTER(WHERE kind='repost'), count(*) FILTER(WHERE kind='follow'),
          count(*) FILTER(WHERE op='delete')
        FROM events WHERE ts>=coalesce(
          (SELECT max(bucket)-interval '30 seconds' FROM activity),
          (SELECT {BIN} FROM events ORDER BY ts LIMIT 1))
        AND ts < (SELECT {BIN}-interval '10 seconds' FROM events ORDER BY ts DESC LIMIT 1)
        GROUP BY 1 ON CONFLICT(bucket) DO UPDATE SET volume=excluded.volume,
          posts=excluded.posts,likes=excluded.likes,replies=excluded.replies,
          reposts=excluded.reposts,follows=excluded.follows,deleted=excluded.deleted""")
    db.execute("DELETE FROM activity WHERE bucket < now()-interval '7 days'")


def statistical(rows):
    if len(rows) < 13:
        return {"status": "insufficient history"}
    samples = np.array([r[1] for r in rows], dtype=float)
    base = samples[:-1]
    median = np.median(base)
    sigma = max(1.0, 1.4826 * np.median(np.abs(base - median)), np.sqrt(median))
    z = float((samples[-1] - median) / sigma)
    return {
        "status": "alert" if abs(z) > 3.5 else "normal",
        "z": round(z, 3),
        "median": float(median),
        "count": int(samples[-1]),
        "at": rows[-1][0],
    }


def resume_position(db):
    # A checkpoint from an older worker can be ahead of every stored event
    # after retention emptied the table. Reprocess only retained versions.
    saved, first, last = db.execute("""SELECT
        (SELECT (detail->>'through')::bigint FROM pipeline WHERE service='analytics'),
        min(n), max(n) FROM events""").fetchone()
    if first is None:
        return 0
    if saved is None or saved > last or saved < first - 1:
        return first - 1
    return saved


def batch_end(db, low):
    # Advance only to an observed bigint ID, even across gaps in the sequence.
    return db.execute(
        """SELECT coalesce(max(n), %s::bigint) FROM
           (SELECT n FROM events WHERE n > %s ORDER BY n LIMIT 6000) batch""",
        (low, low),
    ).fetchone()[0]


def enrich(db, model, low):
    high = batch_end(db, low)
    rows = db.execute(
        """SELECT r.version,r.body,r.lang,e.id FROM records r
        JOIN events e ON e.n=r.version WHERE version>%s AND version<=%s
        AND body IS NOT NULL""",
        (low, high),
    ).fetchall()
    # Stable quarter sample, independent of content. No inferred neutral class.
    eligible = [
        (v, text)
        for v, text, lang, key in rows
        if lang == "en" and text and key[0] in "0123"
    ]
    scores = dict(
        zip(
            (v for v, _ in eligible),
            model.classify([t for _, t in eligible]),
            strict=True,
        )
    )
    with db.transaction():
        if rows:
            db.cursor().executemany(
                """INSERT INTO language_features(version,terms,sentiment)
                SELECT version,%s,%s FROM records WHERE version=%s FOR SHARE
                ON CONFLICT DO NOTHING""",
                [(terms(text), scores.get(v), v) for v, text, _, _ in rows],
            )
        heartbeat(db, "analytics", through=high, texts=len(rows), scores=len(scores))
    return high


def run():
    migrate()
    model = Sentiment()
    with connect() as db:
        low = resume_position(db)
        last = 0
        while True:
            if time.monotonic() - last > 5:
                rollup(db)
                log("analytics", through=low)
                last = time.monotonic()
            high = enrich(db, model, low)
            if high - low < 6000:
                time.sleep(1)
            low = high


if __name__ == "__main__":
    run()
