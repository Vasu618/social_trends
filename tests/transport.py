"""Live acceptance test. Isolated topic, real interruption and replay."""

import asyncio
import time

from pulse.collector import collect, log
from pulse.stream import consumer, decode, publisher


async def verify():
    topic = f"bsky.check.{time.time_ns()}"
    read, sent, unique = set(), set(), set()
    stopped = 0

    async def drain():
        async with consumer(topic, topic) as client:
            while len(read) < len(sent):
                batch = await client.getmany(timeout_ms=5000)
                assert batch
                items, failures = decode(batch)
                assert not failures
                unique.update(e["id"] for m, e in items)
                read.update(
                    (m.partition, m.offset)
                    for records in batch.values()
                    for m in records
                )
                await client.commit()
            assert sent == read
            log("drained", produced=len(sent), consumed=len(read), distinct=len(unique))

    async with publisher(topic) as send:
        expected = set()

        async def accept(events):
            nonlocal stopped
            expected.update(e["id"] for e in events)
            if stopped and len(sent) > stopped + 500:
                events = events + events[:5]
            metadata = await send(events)
            sent.update((m.partition, m.offset) for m in metadata)
            if not stopped and len(sent) >= 500:
                await drain()
                stopped = len(sent)
                log("consumer_offline", topic=topic)
            elif stopped and len(sent) > stopped + 800 and len(sent) > len(expected):
                log("restart", accumulated=len(sent) - stopped)
                await drain()
                assert unique == expected and len(read) > len(unique)
                log(
                    "verified",
                    repeated=len(read) - len(unique),
                    partitions=len({p for p, o in sent}),
                )
                return True

        await collect(accept, topic, max_failures=3)


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(verify(), 90))
