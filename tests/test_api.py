import os
import time

import httpx

URL = os.getenv("TEST_API", "http://127.0.0.1:18081")


def test_endpoints():
    with httpx.Client(base_url=URL, timeout=45) as client:

        def get(path, **q):
            res = client.get("/api/" + path, params=q)
            print(
                path,
                q,
                res.status_code,
                round(res.elapsed.total_seconds(), 3),
                flush=True,
            )
            res.raise_for_status()
            assert "did:" not in res.text and "at://" not in res.text
            return res.json()

        assert len(client.get("/openapi.json").json()["paths"]) >= 9
        assert client.get("/api/stats?window=30d").status_code == 422
        assert client.get("/api/topics?topic=%27").status_code == 422
        assert client.get("/api/stats?language=INVALID").status_code == 422
        assert client.get("/api/missing").status_code == 404
        first = get("overview")
        assert sum(v["count"] or 0 for v in first["history"]) == first["total"] > 0
        assert get("stats")["actors"] > 0
        assert len(get("history")) == 60
        assert get("anomalies")["model"]
        assert get("sentiment")
        term = get("topics")["items"][0]["term"]
        assert get("stats", topic=term)["total"] > 0
        assert get("stats", language="en", window="5m")["total"] > 0
        assert get("stats", window="1h")["total"] > 0
        g = get("graph")
        assert g["links"] and g["ranking"] == get("influence")
        get("graph", language="en")
        get("graph", topic=term)
        assert get("health")["stages"]["postgres"]
        time.sleep(4)
        new = get("overview")
        assert (
            new["watermark"] > first["watermark"]
            and new["retained"] != first["retained"]
            and new["history"] != first["history"]
        )
        print("retained", first["retained"], "to", new["retained"])
