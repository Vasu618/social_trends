# Local verification

These captures contain measurements from the commands below. Incoming volumes and timestamps will differ on every run. Never use the captures as pipeline inputs.

* `./run pulse.collector` opens a new WebSocket and closes it deliberately. Only minimal event metadata goes to the ignored state folder. [Official live subscription protocol](https://bsky.network/docs/jetstream/).
* `./run tests.transport` sends fresh data into a separate Kafka topic, stops the consumer, resumes it, and compares offsets and IDs.
* `./run pytest -qs tests/test_storage.py` tests idempotence against Kafka and field validation in an isolated rollback.
* `./run pytest -qs tests/test_graph.py` verifies reproducibility and incremental updates.
* `./run pytest -qs tests/test_metrics.py` checks local model inference, aggregate consistency and live changes.

An interruption between the transport and storage tests outlasted both Kafka retention and the upstream cursor lookback. See gap.jsonl. The storage run began from a new live tail. No missing events were estimated or interpolated.

## Clean Compose run

The earlier development project was stopped with its volumes intact. A separate Compose project named current started with [zero public tables and zero topics](10-initial.txt). The collector started while the analytics image was building. The completed stack then applied the [four migrations](10-migrations.txt) and started the other containers. The [startup record](10-startup.txt) shows the migration job exiting normally. During [warmup](10-warmup.txt) the model had no score. The UI now calls this state collecting history.

After a rebuild, [the container checks](10-container-tests.txt) matched a newly consumed Jetstream sequence to the database and API. [The Chrome check](10-web.txt) exercised the deployed local web service. The captures are local. No capture here establishes availability on a public host.

The [final 13-test run](10-final-tests.txt) includes live checks, isolated unit cases and a trace from Jetstream through Kafka and SQL to the API. [Chrome results](10-final-web.txt) cover desktop, mobile, interaction and loss of connectivity. [The final snapshot](10-final-status.txt) compares the rendered API interval with its database window. The [two](10-model.jsonl) [model versions](10-model-v2.jsonl) were each loaded from the local MLflow registry. [Offsets](10-offsets.txt) and [integrity counts](10-integrity.jsonl) are separate point-in-time measurements.

## Recovery after an extended interruption

On December 27 the collector reconnected to a valid cursor that replayed events from December 26. The replay was older than the two-hour event retention window. With an empty table, the old analytics query had advanced past the available IDs until the next addition would overflow a 32-bit integer. The updated worker resumes within the retained range and reads the last actual ID in each batch. The [collector log](10-recovery-stream.jsonl) records when the old cursor was archived. The missing interval was left unfilled.

The [14 targeted checks](10-recovery-tests.txt) covered the two regression tests, storage, graph calculations, inference, window statistics, the API and a new end-to-end trace. The storage replay in this file used a rolled-back transaction. The model training history test from the original suite requires 120 new consecutive buckets after a gap. It was outside this targeted run. The [Chrome check](10-recovery-web.txt) verified the local dashboard again.

[The recovered window](10-recovery-status.txt) matched PostgreSQL and used model version 2. Its status was stale. During the catch-up, [at least 24,499 events](10-recovery-burst.txt) had source timestamps in the same second. The model stops advancing when there is no new closed bucket. An [independent subscription](10-recovery-fresh.jsonl) to the live tail received a current batch with source timestamps about four seconds ahead of the host clock. That subscription did not publish to Kafka or change the main cursor. It only checked source availability.

## Full suite after recovery

The first local run on December 28 reached 14 passing tests. The training data check failed because only 21 of the required 120 consecutive five-second intervals were present. After waiting for the live stream to reach 122 intervals, the [unchanged suite passed all 15 tests](10-resumed-tests.txt). The test capture omits a local MLflow instrumentation hint containing the workstation path.

The trainer [registered and reloaded model version 3](10-model-v3.jsonl) with 96 training and 24 holdout windows. The [subsequent snapshot](10-resumed-status.txt) had 210,947 retained events and 14,386 in the most recent minute. The API, chart bins and SQL window agreed. [Chrome checks](10-resumed-web.txt) covered live updates, controls, mobile layout and disconnection. These checks used the local Compose services. Public deployment remains blocked as described in the [deployment guide](../docs/deployment.md).
