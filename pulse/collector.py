"""Bluesky Jetstream live tail. Advance the cursor only after a batch is acknowledged."""

import asyncio
import hashlib
import hmac
import json
import os
import secrets
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlencode

import websockets

STATE = Path(os.getenv("STATE_DIR", ".state"))
SOURCE = os.getenv("JETSTREAM_REGION", "east")
if SOURCE not in ("east", "west"):
    raise ValueError("JETSTREAM_REGION must be east or west")
HOST = f"jetstream.us-{SOURCE}.bsky.network"
COLLECTIONS = {
    "app.bsky.feed.post": "post",
    "app.bsky.feed.like": "like",
    "app.bsky.feed.repost": "repost",
    "app.bsky.graph.follow": "follow",
}
METHOD = "network.bsky.jetstream.subscribeEvents"


def log(action, **fields):
    print(
        json.dumps(
            dict(at=datetime.now(UTC).isoformat(), action=action, **fields),
            separators=(",", ":"),
        ),
        flush=True,
    )


def secret():
    STATE.mkdir(exist_ok=True, parents=True)
    path = STATE / "pseudonym.key"
    if not path.exists():
        with os.fdopen(
            os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as out:
            out.write(secrets.token_bytes(32))
    key = path.read_bytes()
    if len(key) != 32:
        raise ValueError("invalid pseudonym key")
    return key


def parse(frame, key):
    msg = json.loads(frame)
    p = msg["payload"]
    if p["$type"] != METHOD + "#commit":
        raise ValueError("unexpected event")
    kind = COLLECTIONS[p["collection"]]
    op = p["operation"]
    rec = {} if op == "delete" else p["record"]
    if op not in {"create", "update", "delete"} or type(p["seq"]) is not int:
        raise ValueError("bad commit")
    if not p["did"].startswith("did:") or not datetime.fromisoformat(p["time"]).tzinfo:
        raise ValueError("invalid metadata")

    def token(value):
        return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()[:32]

    uri = f"at://{p['did']}/{p['collection']}/{p['rkey']}"
    target = linked = None
    if op != "delete":
        if kind == "post" and rec.get("reply"):
            kind = "reply"
            linked = rec["reply"]["parent"]["uri"]
        elif kind in {"like", "repost"}:
            linked = rec["subject"]["uri"]
        elif kind == "follow":
            target = rec["subject"]
        if linked:
            if not linked.startswith("at://"):
                raise ValueError("bad link")
            target = linked[5:].split("/")[0]
        if target and not target.startswith("did:"):
            raise ValueError("bad subject")
    return {
        "id": token(f"{uri}/{p['rev']}/{op}"),
        "record_id": token(uri),
        "actor": token(p["did"]),
        "target": token(target) if target else None,
        "parent": token(linked) if linked else None,
        "kind": kind,
        "op": op,
        "ts": p["time"],
        "source": HOST,
        "seq": p["seq"],
        "received_us": time.time_ns() // 1000,
        "text": rec.get("text"),
        "lang": (rec.get("langs") or [None])[0],
    }


def archive_gap(checkpoint, cursor, reason, **details):
    gap = checkpoint.with_suffix(f".gap-{time.time_ns()}")
    checkpoint.replace(gap)
    log(
        "coverage_gap",
        host=HOST,
        cursor=cursor,
        reason=reason,
        action_taken="start new live window",
        **details,
    )


def expired_replay(batch, retention_hours):
    tip = max(datetime.fromisoformat(e["ts"]) for e in batch)
    return (datetime.now(UTC) - tip).total_seconds() > retention_hours * 3600


async def collect(
    ack, name="live", interrupt_at=None, max_failures=None, retention_hours=None
):
    """ack(events) returns True to stop. Failure propagates without checkpointing."""
    key = secret()
    checkpoint = STATE / f"{name}-{SOURCE}.cursor"
    cursor = int(checkpoint.read_text()) if checkpoint.exists() else None
    failures = delivered = 0
    while True:
        query = {"collections": list(COLLECTIONS), "kinds": "commit"}
        if cursor is not None:
            query["cursor"] = cursor
        url = f"wss://{HOST}/xrpc/{METHOD}?" + urlencode(query, doseq=True)
        try:
            async with websockets.connect(
                url, subprotocols=["xrpc.v1.json"], open_timeout=12, close_timeout=3
            ) as ws:
                log("connected", host=HOST, resume=cursor, protocol=ws.subprotocol)
                resumed = cursor is not None
                while True:
                    batch = []
                    end = time.monotonic() + 0.25
                    while len(batch) < 250:
                        remain = end - time.monotonic()
                        if batch and remain <= 0:
                            break
                        try:
                            frame = await asyncio.wait_for(
                                ws.recv(), remain if batch else 20
                            )
                        except TimeoutError:
                            if batch:
                                break
                            raise
                        try:
                            event = parse(frame, key)
                        except (
                            ValueError,
                            KeyError,
                            TypeError,
                            IndexError,
                            AttributeError,
                        ) as err:
                            log(
                                "rejected_frame",
                                reason=type(err).__name__,
                                fingerprint=hashlib.sha256(
                                    str(frame).encode()
                                ).hexdigest()[:16],
                            )
                            continue
                        batch.append(event)
                    # A server may accept a cursor older than our entire event
                    # store. Preserve it and disclose the gap before going live.
                    if (
                        resumed
                        and retention_hours
                        and expired_replay(batch, retention_hours)
                    ):
                        archive_gap(
                            checkpoint,
                            cursor,
                            "OutsideRetention",
                            replay_time=batch[-1]["ts"],
                            hours=retention_hours,
                        )
                        cursor = None
                        break
                    resumed = False
                    done = await ack(batch)
                    cursor = batch[-1]["seq"]
                    tmp = checkpoint.with_suffix(".tmp")
                    tmp.write_text(str(cursor))
                    tmp.replace(checkpoint)
                    failures = 0
                    delivered += len(batch)
                    if done:
                        return
                    if interrupt_at and delivered >= interrupt_at:
                        interrupt_at = None
                        log("controlled_disconnect", cursor=cursor)
                        await ws.close(code=1000, reason="recovery test")
        except (
            websockets.WebSocketException,
            TimeoutError,
            ConnectionError,
            OSError,
        ) as err:
            if (
                (
                    isinstance(err, websockets.InvalidStatus)
                    and err.response.status_code == 400
                )
                and b'"CursorTooOld"' in err.response.body
                and checkpoint.exists()
            ):
                archive_gap(checkpoint, cursor, "CursorTooOld")
                cursor = None
                continue
            failures += 1
            log(
                "reconnecting",
                cursor=cursor,
                reason=type(err).__name__,
                attempt=failures,
            )
            if max_failures and failures >= max_failures:
                raise
            await asyncio.sleep(min(30, 2 ** min(failures - 1, 5)))


async def verify():
    seen, kinds, after = set(), Counter(), set()
    boundary = None
    run = f"verify-{time.time_ns()}"
    with (STATE / (run + ".ndjson")).open("w") as events:

        async def count(batch):
            nonlocal boundary
            for e in batch:
                if e["id"] in seen:
                    continue
                seen.add(e["id"])
                if boundary and e["seq"] > boundary:
                    after.add(e["id"])
                summary = {k: e[k] for k in ("id", "ts", "kind", "op", "seq")}
                events.write(json.dumps(summary) + "\n")
                if not kinds[e["kind"]] or len(seen) % 250 == 0:
                    log("event", **summary)
                kinds[e["kind"]] += 1
            if boundary is None and len(seen) >= 450:
                boundary = batch[-1]["seq"]
            return len(seen) >= 1000 and len(after) >= 400 and len(kinds) == 5

        await asyncio.wait_for(collect(count, run, 450, 4), 120)
    saved = int((STATE / f"{run}-{SOURCE}.cursor").read_text())
    assert saved > boundary
    log(
        "verified",
        unique=len(seen),
        by_kind=kinds,
        after_restart=len(after),
        checkpoint=saved,
    )


if __name__ == "__main__":
    asyncio.run(verify())
