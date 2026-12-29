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
