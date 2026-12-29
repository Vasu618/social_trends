import time
from datetime import timedelta

from pulse.db import connect
from pulse.graph import ObservedGraph, observations


def test_incremental_live():
    with connect() as db:

        def read():
            tip = db.execute("SELECT max(ts) FROM events").fetchone()[0]
            return observations(
                db, tip - timedelta(minutes=1), tip + timedelta(microseconds=1)
            )

        first = read()
        g = ObservedGraph()
        g.update(first)
        initial = g.metrics()
        # A repository import can contain only posts. Wait for a new interaction.
        for _ in range(15):
            time.sleep(2)
            second = read()
            if second and second[0] != first[0]:
                break
        adds, drops = g.update(second)
        now = g.metrics()
        other = ObservedGraph()
        other.update(second)
        assert other.metrics() == now
        assert adds and initial != now and now["communities"] > 0
        assert (
            sum(d["weight"] for _, _, d in g.graph.edges(data=True))
            == now["observations"]
        )
        assert now["ranking"] and now["links"]
        print("Added", adds, "removed", drops)
        print({k: v for k, v in now.items() if not isinstance(v, list)})
        print("Top PageRank", now["ranking"][0]["score"], "fixed input reproducible")
