"""Verify three independent SQLite test runs without depending on Django."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

COUNT = 3


def shard(module):
    # Whole modules keep module/class fixtures together. Never use salted hash().
    return int(sha256(("7:" + module).encode()).hexdigest(), 16) % COUNT


def digest(ids):
    return sha256(json.dumps(sorted(ids), separators=(",", ":")).encode()).hexdigest()


def verify(directory, candidate):
    combined = []
    inventories = set()
    for slot in range(COUNT):
        record = json.loads((directory / f"part-{slot}.json").read_text())
        ids = record["ids"]
        if (record["slot"] != slot or record["candidate"] != candidate or
                not ids or record["ran"] != len(ids)):
            raise ValueError(f"Invalid shard {slot}")
        inventories.add(record["inventory"])
        combined.extend(ids)
    if any(n != 1 for n in Counter(combined).values()):
        raise ValueError("Overlapping test IDs")
    if inventories != {digest(combined)}:
        raise ValueError("Incomplete or inconsistent discovery")
    print(f"Verified {len(combined)} distinct tests across {COUNT} shards")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), sys.argv[2])
