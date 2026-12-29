"""Parameterized, event-time analytics. The upper bound is exclusive."""

from collections import Counter
from datetime import timedelta

WINDOWS = {"1m": 60, "5m": 300, "1h": 3600}


def bounds(db, window):
    oldest, tip = db.execute("SELECT min(ts),max(ts) FROM events").fetchone()
    if tip is None:
        return None
    end = tip + timedelta(microseconds=1)  # Include all commits tied at the tip.
    start = end - timedelta(seconds=WINDOWS[window])
    return start, end, oldest


def filters(language, topic, linked=False):
    conditions, params = [], []
    if language:
        conditions.append("p.lang=%s")
        params.append(language)
    if topic:
        conditions.append("x.terms @> ARRAY[%s]::text[]")
        params.append(topic.casefold())
    if not conditions:
        return "", ()
    match = " AND ".join(conditions)
    relation = (
        "(p.version=r.version OR p.record_id=r.parent)"
        if linked
        else "p.version=r.version"
    )
    return (
        f""" AND EXISTS(SELECT 1 FROM records p LEFT JOIN language_features x ON x.version=p.version
                    WHERE {relation} AND {match})""",
        tuple(params),
    )


def topics(db, start, end, oldest, language=None, topic=None):
    previous = start - (end - start)
    complete = oldest <= previous
    clause, params = filters(language, topic)
    # Keep text and author IDs inside PostgreSQL. Return only aggregate counts.
    rows = db.execute(
        f"""WITH terms AS (
          SELECT e.ts >= %s AS recent, r.actor, unnest(f.terms) AS term
          FROM language_features f JOIN records r ON r.version=f.version
          JOIN events e ON e.n=f.version WHERE e.ts>=%s AND e.ts<%s {clause}
        ), counts AS (
          SELECT term, count(*) FILTER(WHERE recent) AS current_count,
                 count(*) FILTER(WHERE NOT recent) AS prior_count
          FROM terms GROUP BY term
          HAVING count(DISTINCT actor) FILTER(WHERE recent)>=3
        )
        SELECT term,current_count,prior_count,
               (current_count-prior_count)/sqrt((current_count+prior_count)::float) AS lift
        FROM counts ORDER BY CASE WHEN %s THEN
            (current_count-prior_count)/sqrt((current_count+prior_count)::float)
            ELSE current_count END DESC,current_count DESC,term LIMIT 16""",
        (start, previous if complete else start, end, *params, complete),
    )
    return {
        "comparison": "ready" if complete else "insufficient history",
        "items": [
            {
                "term": w,
                "count": now,
                "previous": prior if complete else None,
                "lift": round(lift, 2) if complete else None,
            }
            for w, now, prior, lift in rows
        ],
    }


def activity(db, start, end, oldest, language=None, topic=None):
    width = int((end - start).total_seconds()) // 60
    clause, params = filters(language, topic)
    join = "JOIN records r ON e.n=r.version" if clause else ""
    points = db.execute(
        f"""SELECT date_bin(%s::interval,e.ts,%s), e.kind,count(*)
        FROM events e {join} WHERE e.ts>=%s AND e.ts<%s {clause}
        GROUP BY 1,2 ORDER BY 1""",
        (timedelta(seconds=width), start, start, end, *params),
    ).fetchall()
    buckets, types = Counter(), Counter()
    for t, k, count in points:
        buckets[t] += count
        types[k] += count
    actors = db.execute(
        f"""SELECT count(DISTINCT r.actor) FROM events e
        JOIN records r ON e.n=r.version WHERE e.ts>=%s AND e.ts<%s {clause}""",
        (start, end, *params),
    ).fetchone()[0]
    sentiments = dict(
        db.execute(
            f"""SELECT f.sentiment,count(*) FROM events e
        JOIN records r ON e.n=r.version JOIN language_features f ON f.version=r.version
        WHERE e.ts>=%s AND e.ts<%s AND f.sentiment IS NOT NULL {clause}
        GROUP BY 1""",
            (start, end, *params),
        ).fetchall()
    )
    # Missing data is a gap. A filter may have zero matches within an observed interval.
    coverage = buckets
    if clause:
        coverage = {
            t[0]
            for t in db.execute(
                """SELECT DISTINCT date_bin(%s::interval,ts,%s)
                   FROM events WHERE ts>=%s AND ts<%s""",
                (timedelta(seconds=width), start, start, end),
            )
        }
    times = [start + timedelta(seconds=i * width) for i in range(60)]
    history = [{"at": t, "count": buckets[t] if t in coverage else None} for t in times]
    return {
        "total": sum(types.values()),
        "actors": actors,
        "types": types,
        "sentiment": sentiments,
        "history": history,
        "seconds_per_point": width,
        "coverage": "ready"
        if oldest <= start and len(coverage) == 60
        else "insufficient history",
    }
