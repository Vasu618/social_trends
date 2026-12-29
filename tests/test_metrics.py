import time

from pulse.analytics import statistical
from pulse.db import connect
from pulse.metrics import WINDOWS, activity, bounds, topics
from pulse.nlp import Sentiment


def test_live_inference():
    with connect() as db:
        rows = db.execute("""SELECT body,sentiment FROM records r JOIN language_features f
                      USING(version) WHERE sentiment IS NOT NULL AND lang='en' LIMIT 16""").fetchall()
        assert len(rows) == 16
        model = Sentiment()
        result = model.classify([t for t, _ in rows])
        agreement = sum(a == b for a, (_, b) in zip(result, rows))
        print(
            "DistilBERT inference",
            result.count("positive"),
            "positive,",
            result.count("negative"),
            "negative, repeated labels matching",
            agreement,
        )
        # Dynamic quantization scales vary slightly with batch composition.
        assert agreement >= 13


def test_live_metrics():
    with connect() as db:
        for w in WINDOWS:
            interval = bounds(db, w)
            a = activity(db, *interval)
            t = topics(db, *interval)
            print(
                w,
                a["coverage"],
                a["total"],
                "events",
                a["actors"],
                "accounts",
                a["sentiment"],
                "terms",
                len(t["items"]),
                "comparison",
                t["comparison"],
            )
            assert sum(p["count"] or 0 for p in a["history"]) == a["total"] > 0
            assert t["items"] and a["sentiment"]
        scores = db.execute(
            "SELECT bucket,volume FROM activity ORDER BY bucket DESC LIMIT 60"
        ).fetchall()[::-1]
        alert = statistical(scores)
        print("Activity baseline", alert)
        assert alert["status"] in ("normal", "alert")
        first = activity(db, *bounds(db, "1m"))
        time.sleep(3)
        second = activity(db, *bounds(db, "1m"))
        print("Updated counts", first["total"], second["total"])
        assert first["history"] != second["history"]
