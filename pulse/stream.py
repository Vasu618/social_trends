"""Ordered per-record Kafka transport with acknowledged, replayable batches."""

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager

from aiokafka import AIOKafkaConsumer, AIOKafkaProducer
from aiokafka.admin import AIOKafkaAdminClient, NewTopic
from aiokafka.errors import KafkaError, TopicAlreadyExistsError

from pulse.collector import collect, log

BROKER = os.getenv("KAFKA_BOOTSTRAP", "127.0.0.1:19192")
TOPIC = os.getenv("KAFKA_TOPIC", "bsky.commits.v1")
GROUP = os.getenv("KAFKA_GROUP", "postgres-v1")


async def prepare(topic):
    admin = AIOKafkaAdminClient(bootstrap_servers=BROKER)
    await admin.start()
    try:
        await admin.create_topics([NewTopic(topic, 3, 1)])
    except TopicAlreadyExistsError:
        pass
    finally:
        await admin.close()


@asynccontextmanager
async def publisher(topic=TOPIC):
    await prepare(topic)
    async with AIOKafkaProducer(
        bootstrap_servers=BROKER,
        enable_idempotence=True,
        acks="all",
        linger_ms=8,
        compression_type="gzip",
    ) as producer:

        async def send(events):
            messages = [
                (e["record_id"].encode(), json.dumps(e, separators=(",", ":")).encode())
                for e in events
            ]
            for attempt in range(5):
                try:
                    pending = [
                        await producer.send(topic, value, key)
                        for key, value in messages
                    ]
                    return await asyncio.gather(*pending)
                except KafkaError as err:
                    log("publish_error", attempt=attempt + 1, reason=type(err).__name__)
                    if not err.retriable or attempt == 4:
                        raise
                    await asyncio.sleep(2**attempt)

        yield send


def consumer(topic=TOPIC, group=GROUP):
    return AIOKafkaConsumer(
        topic,
        bootstrap_servers=BROKER,
        group_id=group,
        enable_auto_commit=False,
        auto_offset_reset="earliest",
        max_poll_records=1000,
        retry_backoff_ms=500,
    )


def decode(messages):
    """Keep offsets for *all* messages. Apply each stable event ID once per batch."""
    unique, rejected = {}, []
    for records in messages.values():
        for m in records:
            try:
                e = json.loads(m.value)
                if not isinstance(e["id"], str) or m.key != e["record_id"].encode():
                    raise ValueError("bad key")
                unique.setdefault(e["id"], (m, e))
            except (ValueError, AttributeError, TypeError, KeyError):
                rejected.append((m, "invalid Kafka envelope"))
    return list(unique.values()), rejected


async def run():
    async with publisher() as send:
        total, last = 0, time.monotonic()

        async def produce(events):
            nonlocal total, last
            await send(events)
            total += len(events)
            if time.monotonic() - last >= 10:
                log("published", topic=TOPIC, total=total, seq=events[-1]["seq"])
                last = time.monotonic()

        hours = max(1, int(os.getenv("RETENTION_HOURS", "2")))
        await collect(produce, retention_hours=hours)


if __name__ == "__main__":
    asyncio.run(run())
