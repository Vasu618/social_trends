# Current

A live Bluesky dashboard for the public activity observed by one Jetstream collector. The application builds a weighted interaction graph, ranks accounts, finds emerging terms, classifies a sample of English posts and detects unusual changes in activity. The time range and filters apply to a bounded observation window. This is not a census of Bluesky.

**Deployment status** — The platform runs locally with live Bluesky events. [Verification records](evidence/) cover ingestion, processing, analytics, training, APIs, the browser and Docker Compose. Phase 10 remains open because there is no existing Oracle Always Free VM for the backend. The Vercel Hobby workspace was verified, and no public frontend was deployed. See the [deployment instructions](docs/deployment.md) for the remaining checks. The URLs below are local to the machine running the stack.

## Run the stack

Use Docker with Compose v2.24.4 or later. The build needs access to Docker Hub, Debian packages, PyPI, Hugging Face and npm. Runtime needs outbound TLS WebSockets to the selected [Jetstream v2 region](https://bsky.network/docs/jetstream/). The collector needs no Bluesky login. Leave ports 5173, 18081, 15001, 15439 and 19192 available on loopback.

From the repository root, create a local password once and start the containers. The password command uses OpenSSL and will not replace an existing environment file.

```sh
if [ ! -e .env ]; then
  (umask 077 && printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)" > .env)
fi
docker compose config --quiet
docker compose up --build --wait -d --wait-timeout 180
docker compose ps
```

If you copied [.env.example](.env.example) instead, fill its empty password in your local `.env` before starting. Keep the same password across restarts of an initialized database. Docker builds the processor and collector from Dockerfile.stream, and the analytics, training, migration, MLflow and API services from Dockerfile. The migration job exits successfully after applying outstanding SQL files. Allow additional time for network downloads during the first build.

| Local service | Address |
| --- | --- |
| Dashboard | [127.0.0.1:5173](http://127.0.0.1:5173/) |
| Pipeline health | [127.0.0.1:5173/api/health](http://127.0.0.1:5173/api/health) |
| Interactive API reference | [127.0.0.1:18081/docs](http://127.0.0.1:18081/docs) |
| MLflow | [127.0.0.1:15001](http://127.0.0.1:15001/) |

The dashboard starts with the available history. It can show partial windows while filling the database. The model requires 120 consecutive complete five-second buckets after discarding the first potentially partial interval. Allow a little over ten minutes on an uninterrupted stream. No labels or scores are synthesized during startup. Change the time range or language, select a topic to filter, and select a ranked account to highlight it in the graph. The pause control stops refreshing the analytical views. Ingestion and health checks continue.

```sh
curl -fsS http://127.0.0.1:5173/api/health
docker compose logs --tail 20 collector processor analytics training
docker compose exec -T postgres psql -U trends -d trends -c \
  'SELECT kind, count(*), max(ts) FROM events GROUP BY kind ORDER BY kind'
docker compose exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh \
  --bootstrap-server kafka:9092 --describe --group postgres-v1
```

Use `docker compose stop` to pause the stack, and `docker compose start` to resume existing containers. `docker compose down` removes containers and keeps named volumes. Removing volumes deletes retained data, the pseudonym key, checkpoints and model artifacts.

## Architecture

```mermaid
flowchart LR
    J[Public Jetstream v2] -->|WSS · filtered commits| C[Async Python collector]
    C -->|Keyed JSON batches| K[Apache Kafka]
    C -->|Acknowledged cursor| V[Checkpoint volume]
    K --> P[Validating consumer]
    P -->|Transactional merge| D[(PostgreSQL)]
    D --> W[Terms · DistilBERT · 5 s rollups]
    W --> D
    D --> G[NetworkX · Louvain · PageRank]
    D --> T[Chronological training and scoring]
    T --> M[MLflow tracking and registry]
    M -->|Reload and verify| T
    T -->|Holdout and future scores| D
    G --> A[FastAPI]
    D --> A
    A -->|Polled JSON| R[React and D3]
```

* The collector filters AT Protocol commits to posts, likes, reposts and follows. Replies come from the parent reference of a post. It pseudonymizes identifiers before sending to Kafka. An atomic region-specific checkpoint advances only after broker acknowledgement. Replaying the last cursor can redeliver a commit. When Jetstream rejects an old cursor or the entire first replay batch predates local retention, the collector archives that cursor, logs a coverage gap and starts a new live window. Events between the old cursor and the new window can be missing.
* The three-partition topic uses the pseudonymous record key for ordering. The processor validates and merges each batch before committing Kafka offsets. Stable event IDs deduplicate across crashes. [SQL migrations](migrations/) define the audit trail, current records, rejected offsets, enrichment, aggregate activity and scores. Updates and deletes replace current state. A delete clears content, and superseded features are removed.
* The graph service diffs observation IDs, removes expired or superseded versions, and adds new interactions. Each current non-self interaction contributes a directed unit of weight. Canonically sorted inputs and a fixed Louvain seed support repeatable metrics. The dashboard draws a subset of high-ranked accounts and their actual neighbors. PageRank and in-degree centrality use the complete bounded graph.
* The analytics worker extracts distinct normalized terms per post. At least three observed authors must use a term for it to appear. A deterministic hash selects roughly one quarter of nonempty English-tagged posts and replies for local binary sentiment inference. The separate trainer fits an Isolation Forest and compares it to a robust statistical baseline. MLflow keeps its internal metadata and artifacts on the experiments volume. PostgreSQL remains the source for training data and live scores.

## Settings and limits

| Variable | Default | Effect |
| --- | --- | --- |
| JETSTREAM_REGION | east | East or west live tail. Sequence numbers are regional. |
| RETENTION_HOURS | 2 | PostgreSQL event, record and rejection retention and the collector's replay horizon. Minimum one hour. |
| GRAPH_LIMIT | 8000 | Most recent qualifying interactions for graph calculations. |
| RETRAIN_SECONDS | 3600 | Minimum 60 seconds between scheduled fits. |
| WEB_ORIGINS | Local dashboard origins | Exact comma-separated CORS allowlist. |

Kafka retention is two hours, subject to segment rotation and cleanup. Activity and scores are kept seven days. MLflow artifacts and its aggregate training snapshots persist separately and require storage monitoring. A one-hour trend comparison needs two observed hours. Collection gaps, missing language tags, unusually large repository batches and delayed processing can affect the numbers. The single broker and database do not provide high availability. See the [benchmark](docs/benchmark.md) for measured throughput, latency and resource usage.

**Privacy** — Only filtered public commits are requested. The stream contains public text which may itself contain personal information. Kafka briefly retains that text. The processor strips URLs and tokens with an @ sign and retains at most 1,500 characters per current post. This is minimization, not a guarantee of anonymity. Keep internal services private. The public API omits full text, DIDs, handles and source URIs. Truncated keyed account IDs can still be correlated across windows. Public topic terms are derived from user-generated content and may be offensive. Do not interpret alerts as judgments about individual accounts.

## Tests and development

Use Python 3.11 for the host test environment and Node 24 or later for web development. Install the host dependencies only if running tests or editing services outside Compose. The helper `./run` loads the trusted local `.env`. Keep it limited to shell-compatible assignments. The live checks require an active stream, enough observations for the trained model, and incoming matching interactions.

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
./run pulse.collector
./run tests.transport
./run pytest -q -s tests
./run tests.benchmark
cd web
npm ci
npx playwright install chromium
npm test
```

The collector check prints event metadata and tests a controlled reconnect. The transport and paced benchmark checks use isolated Kafka topics and genuine fresh events. Automated unit fixtures never enter the operational stream. The database quarantine test runs in a rolled-back transaction. Browser tests need the running dashboard and use local Chrome on macOS or Playwright Chromium elsewhere. For a host-run frontend, stop the Compose frontend and run `npm run dev -- --host 127.0.0.1` in `web/`. Vite proxies API calls to the local FastAPI port. Avoid running a second processor or collector against the same deployment.

[API and filters](docs/api.md) · [Model evaluation](docs/model.md) · [Measurements](docs/benchmark.md) · [Deployment instructions](docs/deployment.md) · [Verification records](evidence/)
