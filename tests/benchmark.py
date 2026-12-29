"""Bounded transport exercise plus a separate 20-second live storage sample."""

import asyncio
import subprocess
import time
from datetime import timedelta

from pulse.collector import collect, log
from pulse.db import connect
from pulse.stream import consumer, decode, publisher


async def paced():
    topic = f"bsky.benchmark.{time.time_ns()}"
    events = []

    async def capture(batch):
        events.extend(batch)
        return len(events) >= 3000

    await collect(capture, topic, max_failures=3)
    sample = events[:3000]
    async with publisher(topic) as send, consumer(topic, topic) as client:
        sent, read = set(), set()

        async def receive():
            while len(read) < len(sample):
                messages = await client.getmany(timeout_ms=5000)
                entries, rejected = decode(messages)
                assert not rejected
                read.update((m.partition, m.offset) for m, e in entries)
                await client.commit()

        task = asyncio.create_task(receive())
        start = time.monotonic()
        for i in range(0, len(sample), 100):
            await asyncio.sleep(max(0, start + i / 500 - time.monotonic()))
            metadata = await send(sample[i : i + 100])
            sent.update((m.partition, m.offset) for m in metadata)
        await asyncio.wait_for(task, 20)
        elapsed = time.monotonic() - start
        assert read == sent
        log(
            "controlled_kafka",
            source="live Jetstream",
            target_eps=500,
            batch_size=100,
            messages=len(read),
            seconds=elapsed,
            eps=len(read) / elapsed,
        )


def measure_storage():
    with connect() as db:
        start = db.execute("SELECT clock_timestamp()").fetchone()[0]
        time.sleep(20)
        end = start + timedelta(seconds=20)
        n, latency = db.execute(
            """SELECT count(*),percentile_cont(ARRAY[0.5,0.95,0.99])
           WITHIN GROUP(ORDER BY extract(epoch FROM stored-received)*1000)
           FROM events WHERE stored >=%s AND stored<%s""",
            (start, end),
        ).fetchone()
        assert n > 0
        log(
            "live_storage",
            start=str(start),
            end=str(end),
            received_to_insert_p50_p95_p99_ms=latency,
            rows=n,
            eps=n / 20,
            database_bytes=db.execute(
                "SELECT pg_database_size(current_database())"
            ).fetchone()[0],
        )
        running = subprocess.check_output(
            ["docker", "compose", "ps", "-q", "--status", "running"], text=True
        ).split()
        if running:
            for line in subprocess.check_output(
                [
                    "docker",
                    "stats",
                    "--no-stream",
                    "--format",
                    "{{.Name}} {{.CPUPerc}} {{.MemUsage}}",
                    *running,
                ],
                text=True,
            ).splitlines():
                service, cpu, memory = line.split(maxsplit=2)
                log("snapshot", service=service, cpu=cpu, memory=memory)


async def benchmark():
    await asyncio.wait_for(paced(), 90)
    await asyncio.to_thread(measure_storage)


if __name__ == "__main__":
    asyncio.run(benchmark())
