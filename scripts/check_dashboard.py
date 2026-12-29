"""Verify browser access, live scoring, graph data and two advancing snapshots."""

import argparse
import time
from urllib.parse import urlsplit

import httpx


def origin(value):
    u = urlsplit(value)
    local = u.hostname in {"127.0.0.1", "localhost", "::1"}
    if (
        not u.hostname
        or u.username is not None
        or u.password is not None
        or u.scheme not in ({"https", "http"} if local else {"https"})
        or u.path not in ("", "/")
        or u.query
        or u.fragment
    ):
        raise argparse.ArgumentTypeError("Use a plain HTTPS origin or loopback address")
    return value.rstrip("/")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def check(dashboard, api):
    with httpx.Client(timeout=45, headers={"Origin": dashboard}) as client:
        page = client.get(dashboard + "/").raise_for_status()
        require('id="root"' in page.text and "/assets/" in page.text, "Missing built app")

        def get(endpoint):
            r = client.get(api + "/api/" + endpoint).raise_for_status()
            if api != dashboard:
                require(
                    r.headers.get("access-control-allow-origin") == dashboard,
                    "The API did not allow the dashboard origin",
                )
            require("did:" not in r.text and "at://" not in r.text, "Raw AT identifier")
            return r.json()

        def observe():
            health = get("health")
            print("Health", health["checked"], health["status"], health["lag_seconds"])
            require(health["status"] == "live" and all(health["stages"].values()), "Feed is not live")
            data = get("overview")
            total = sum(point["count"] or 0 for point in data["history"])
            require(total == data["total"] > 0, "Time series mismatch")
            require(data["model"] and data["model"]["version"], "Missing live scores")
            print("Window", data["end"], "events", total, "watermark", data["watermark"])
            return data

        before = observe()
        graph = get("graph")
        require(graph["vertices"] and graph["links"] and graph["ranking"], "Empty graph")
        print("Graph", len(graph["vertices"]), "vertices", len(graph["links"]), "links")
        time.sleep(6)
        after = observe()
        require(after["watermark"] > before["watermark"], "No new events")
        require(after["end"] > before["end"] and after["history"] != before["history"], "Window stalled")
        print("Verified two advancing windows and the interaction graph")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dashboard", type=origin)
    parser.add_argument("api", type=origin)
    args = parser.parse_args()
    check(args.dashboard, args.api)
