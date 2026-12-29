# Aggregate API

Use GET requests. Interactive OpenAPI documentation is available at [/docs](http://127.0.0.1:18081/docs). All returned dates are UTC. JSON validation failures return 422. Missing data during initial collection and database outages return 503.

| Path | Result |
| --- | --- |
| /api/overview | Repeatable-read snapshot, including topic, sentiment, history and alert data |
| /api/stats | Event mix, window total, retained total and distinct current authors |
| /api/topics | Terms occurring in posts by at least three authors |
| /api/history | 60 event-time bins, with null for missing observations |
| /api/sentiment | Counts of positive and negative classifications |
| /api/graph | Louvain summary, weighted links and pseudonymous nodes |
| /api/influence | Highest weighted PageRank scores and in-degree centralities |
| /api/anomalies | Latest model score, threshold, statistical baseline and up to eight alerts |
| /api/health | Freshness, broker reachability and worker health |

All except health accept `window=1m`, `5m` or `1h`. Anomaly scores cover the whole stream. Other analytical routes accept `language=en` or another two- or three-letter code and `topic=music` for a single normalized term. URL-encode a leading hash as %23. With content filters, counts cover matching current posts and replies. The graph also includes observed interactions with matching records. Unfiltered activity includes all operations. Posts without declared language remain unclassified. No account lookup or raw record endpoint exists.

An observation ends just after the latest Jetstream timestamp so commits with identical timestamps are included. A comparison requires an earlier window. Topic lift divides the count difference by the square root of the sum of counts. Terms appear at most once per text. This is a frequency heuristic, not a significance test. Current record content disappears on edit or deletion. Event audit entries and previously aggregated volumes remain until retention expires.

The browser polls health every four seconds, overview about every 5.5 seconds (18 seconds for one hour), and graph every 24 seconds after the preceding request finishes. This batches high-volume events and avoids rerunning Louvain for every commit. The server caches summaries for three seconds and graphs for 15 seconds per filter set. Event timestamps can lag behind receipt during replay. Health derives the Jetstream indicator from recent receipts through storage, and tests broker TCP reachability. A disconnected path can have multiple causes. A stale or incomplete view must not be interpreted as zero activity.
