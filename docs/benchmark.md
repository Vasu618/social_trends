# Local measurements, 26 December 2026 UTC

Apple Silicon macOS host with 16 GiB RAM and 10 logical CPUs. Apache Kafka 4.1.1 and PostgreSQL 18 ran in Docker Desktop with 7.75 GiB available to the VM. Python 3.11 services ran on the host. These are short single-host observations. They do not establish sustainable capacity or performance on Oracle Cloud.

| Run | Kafka records and elapsed | Live inserts in 20 s | Rows/s | Receive to insert p50 / p95 / p99 |
| --- | --- | --- | --- | --- |
| 16:49 | 3,000 in 5.823 s | 1,768 | 88.40 | 113.87 / 260.48 / 266.90 ms |
| 16:51 | 3,000 in 5.824 s | 4,369 | 218.45 | 164.41 / 264.09 / 269.64 ms |

Run `./run tests.benchmark`. Each paced producer sent batches of 100 genuine newly received events to a separate three-partition topic starting immediately, targeting 500/s. The last batch starts at 5.8 seconds. The consumer committed after decoding and offset sets matched. The independent live storage test sampled the main pipeline afterward. Latency starts at collector parsing and ends at the database insert timestamp, before commit. Upstream delay and time until browser refresh are excluded. Source timestamps sometimes led the host by several seconds.

Kafka used 482.4 and 484.8 MiB with 1.90% and 3.26% CPU. PostgreSQL used 484.9 and 686.7 MiB with 45.45% and 4.16% CPU. Analytics used 172,672 and 113,888 KiB RSS with 190.9% and 16.4% CPU. These are point samples, not peaks. The database measured 972,601,023 bytes in the second run. See [first capture](../evidence/09-benchmark.jsonl) and [second capture](../evidence/09-benchmark-recovery.jsonl) for process-level samples.

A burst of commits carrying identical source times caused event-time lag above 100 seconds, and inference temporarily fell behind ingestion. The dashboard identified stale and degraded states. The original window excluded the newest second, so new tied records did not appear in the test. The corrected upper bound includes every commit at the newest timestamp. Two subsequent checks encountered the NLP backlog. After catch-up the full live suite passed. The hour view had only a partial history and took 4.641 seconds in the final API test. Large windows can delay other requests.

The [end-to-end test](../evidence/09-tests.txt) matched Jetstream sequence 30052413864 to Kafka partition 1, offset 1692219, and verified its presence in a database interval with the same 24,407 events as the API. The [interruption test](../evidence/09-replay.jsonl) matched all 1,505 produced offsets, including 975 queued offline, with 1,494 distinct IDs. The [browser recovery test](../evidence/08-recovery.txt) observed a stale warning and return to live status after suspending and resuming the collector.

## Fully containerized sample

In the [Compose measurement](../evidence/10-benchmark.jsonl) the 3,000-message paced run took 5.824 seconds. Kafka reported transient partition leadership retries at startup. The produced and consumed offset sets matched. Between 17:08:25.991 and 17:08:45.991 UTC the main processor inserted 8,228 genuine events, or 411.4/s. The receive-to-insert p50, p95 and p99 were 134.24, 258.56 and 266.90 milliseconds. Different traffic arrived during each sample. The figures do not establish a speed advantage over the earlier runs.

| Service | CPU snapshot | Memory snapshot |
| --- | ---: | ---: |
| Kafka | 3.12% | 402.2 MiB |
| PostgreSQL | 10.43% | 249.9 MiB |
| Collector | 4.53% | 26.99 MiB |
| Processor | 1.72% | 29.71 MiB |
| Analytics | 21.41% | 259.8 MiB |
| Training | 0.00% | 171 MiB |
| MLflow | 14.87% | 1.986 GiB |
| FastAPI | 1.09% | 152.8 MiB |
| Frontend | 0.00% | 17.36 MiB |

The model was collecting history when sampled. Training and peak inference loads can exceed these values. The Docker VM reported 7.75 GiB available. PostgreSQL occupied 345,716,415 bytes at measurement time. The clean project quarantined 266 repost records with missing subjects during the early sample. They were excluded from the graph.

## Burst recovery and final checks

A later language-filtered graph request timed out during a large import. Profiling on the retained window located the stall in NetworkX's Louvain neighbor iteration. The final implementation uses NetworkX directed graphs and computes Louvain gains with integer counts at resolution one. This avoids repeated moves on rounded ties. Five subsets of the affected interval completed after the change. The [final test run](../evidence/10-final-tests.txt) measured the English graph endpoint at 0.283 seconds. The partial one-hour stats request took 7.076 seconds, so wide windows can still be slow.

The initial Compose sample included MLflow's default background job pool. The trainer already owns retraining, so the tracking server now disables job execution. A later Docker sample measured 399.8 MiB for the tracking container. The application successfully registered and reloaded another version after this change. This is a point measurement under a different workload.
