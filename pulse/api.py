"""Read-only aggregate API. All endpoints omit raw identifiers and text."""

import os
import socket
from collections import OrderedDict
from datetime import UTC, datetime
from threading import Lock
from time import monotonic
from typing import Annotated, Literal

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from pulse.analytics import statistical
from pulse.db import connect
from pulse.graph import ObservedGraph, observations
from pulse.metrics import activity, bounds, filters, topics
from pulse.stream import BROKER

app = FastAPI(
    title="Current • Bluesky observations",
    version="1.0",
    description="Read-only aggregates. All timestamps are UTC. Windows follow the newest observed event.",
)
origins = os.getenv("WEB_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(
    ","
)
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET"])


@app.exception_handler(psycopg.Error)
def storage_failure(request, exc):
    return JSONResponse(
        status_code=503, content={"detail": "Database unavailable or query timed out"}
    )


def selection(
    window: Literal["1m", "5m", "1h"] = "1m",
    language: Annotated[str | None, Query(pattern="^[a-z]{2,3}$")] = None,
    topic: Annotated[str | None, Query(pattern=r"^#?[\p{L}_]{3,30}$")] = None,
):
    return window, language, topic


Selection = Annotated[tuple, Depends(selection)]
cache = OrderedDict()
graphs = OrderedDict()
mutex = Lock()
graph_lock = Lock()


def read(mode, selection):
    window, language, topic = selection
    key = (mode, selection)
    with graph_lock if mode == "graph" else mutex:
        hit = cache.get(key)
        if hit and hit[0] > monotonic():
            return hit[1]
        with connect() as db, db.transaction():
            db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            db.execute("SET LOCAL statement_timeout='20s'")
            period = bounds(db, window)
            if not period:
                raise HTTPException(503, "Waiting for Jetstream events")
            start, end, _oldest = period
            watermark = db.execute("SELECT max(n) FROM events").fetchone()[0]
            result = {
                "start": start,
                "end": end,
                "window": window,
                "language": language,
                "topic": topic,
                "watermark": watermark,
            }
            if mode == "graph":
                clause, params = filters(language, topic, linked=True)
                rows = observations(db, start, end, clause, params)
                graph = graphs.setdefault(selection, ObservedGraph())
                graphs.move_to_end(selection)
                if len(graphs) > 4:
                    graphs.popitem(last=False)
                graph.update(rows)
                result.update(graph.metrics())
            else:
                result.update(activity(db, *period, language, topic))
                result["topics"] = topics(db, *period, language, topic)
                result["retained"] = db.execute(
                    "SELECT count(*) FROM events"
                ).fetchone()[0]
                rows = db.execute("""SELECT bucket,volume FROM activity
                    ORDER BY bucket DESC LIMIT 60""").fetchall()[::-1]
                result["baseline"] = statistical(rows)
                latest = db.execute("""SELECT bucket,score,cutoff,model_version FROM scores
                                     ORDER BY bucket DESC LIMIT 1""").fetchone()
                result["model"] = (
                    {
                        "at": latest[0],
                        "score": latest[1],
                        "cutoff": latest[2],
                        "version": latest[3],
                        "alert": latest[1] > latest[2],
                    }
                    if latest
                    else None
                )
                result["alerts"] = [
                    {"at": t, "score": s, "limit": c, "volume": v}
                    for t, s, c, v in db.execute(
                        """
                    SELECT bucket,score,cutoff,volume FROM scores JOIN activity USING(bucket)
                    WHERE bucket>=%s AND bucket<%s AND score>cutoff ORDER BY bucket DESC LIMIT 8""",
                        (start, end),
                    )
                ]
        cache[key] = (monotonic() + (15 if mode == "graph" else 3), result)
        if len(cache) > 64:
            cache.popitem(last=False)
        return result


@app.get("/api/overview")
def overview(q: Selection):
    """Consistent dashboard snapshot. Model alerts and retained count are stream-wide."""
    return read("overview", q)


@app.get("/api/graph")
def graph(q: Selection):
    """Weighted recent interactions with a connected subset for rendering."""
    return read("graph", q)


@app.get("/api/influence")
def influence(q: Selection):
    """PageRank and in-degree centrality of observed pseudonymous accounts."""
    return graph(q)["ranking"]


@app.get("/api/stats")
def stats(q: Selection):
    """Window counts, current actors, event mix and unfiltered retained event count."""
    snap = overview(q)
    return {
        k: snap[k]
        for k in ("start", "end", "total", "actors", "types", "retained", "coverage")
    }


@app.get("/api/topics")
def trends(q: Selection):
    """Post frequencies with a minimum of three distinct observed authors."""
    return overview(q)["topics"]


@app.get("/api/sentiment")
def sentiment(q: Selection):
    """Binary predictions for sampled English-tagged posts only."""
    return overview(q)["sentiment"]


@app.get("/api/history")
def history(q: Selection):
    """Sixty equal-width bins. Null indicates missing observations."""
    return overview(q)["history"]


@app.get("/api/anomalies")
def anomalies(window: Literal["1m", "5m", "1h"] = "1m"):
    """Global activity scores over the selected interval. No per-topic model."""
    snap = overview((window, None, None))
    return {k: snap[k] for k in ("baseline", "model", "alerts")}


@app.get("/api/health")
def health():
    """Broker reachability, worker heartbeats and event freshness."""
    try:
        host, port = BROKER.split(":")
        with socket.create_connection((host, int(port)), timeout=1):
            broker = True
    except OSError:
        broker = False
    with connect() as db:
        tip = db.execute(
            "SELECT ts,received,stored,n FROM events ORDER BY n DESC LIMIT 1"
        ).fetchone()
        workers = {
            name: {"updated": t, "detail": d}
            for name, t, d in db.execute("SELECT * FROM pipeline")
        }
        languages = [
            r[0]
            for r in db.execute("""SELECT lang FROM (SELECT lang FROM records
           WHERE lang IS NOT NULL ORDER BY version DESC LIMIT 4000) a
           WHERE lang IS NOT NULL GROUP BY 1 ORDER BY count(*) DESC LIMIT 12""")
        ]
    now = datetime.now(UTC)

    def age(t):
        return max(0, round((now - t).total_seconds(), 1))

    ages = {k: age(v["updated"]) for k, v in workers.items()}
    received = bool(tip and age(tip[1]) < 15)
    fresh = bool(received and age(tip[0]) < 20)
    stages = {
        "jetstream": received,
        "kafka": broker,
        "postgres": True,
        "processor": ages.get("processor", 100) < 15,
        "analytics": bool(
            ages.get("analytics", 100) < 30
            and tip
            and tip[3] - int(workers["analytics"]["detail"]["through"]) < 15000
        ),
        "model": ages.get("model", 100) < 40
        and workers["model"]["detail"]["status"] == "scoring",
    }
    state = (
        "disconnected"
        if not broker or not received
        else (
            "stale" if not fresh else ("live" if all(stages.values()) else "degraded")
        )
    )
    detail = workers.get("model", {}).get("detail", {})
    if (
        state == "degraded"
        and ages.get("model", 100) < 20
        and detail.get("status") == "insufficient history"
        and all(v for k, v in stages.items() if k != "model")
    ):
        state = "warming"
    return {
        "status": state,
        "checked": now,
        "latest": tip[0] if tip else None,
        "training": detail,
        "lag_seconds": age(tip[0]) if tip else None,
        "stages": stages,
        "languages": languages,
    }
