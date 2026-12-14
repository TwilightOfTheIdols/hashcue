"""Replay synthetic writes against the live universal save path. No user database needed."""
from collections import Counter
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

import numpy as np

from embedding_trials import documents, Encoder, write_fixture
from memory_db import EMBEDDING_MODEL, MemoryStore, insert_record


class ProbeConnection(sqlite3.Connection):
    """Keep every independent proposal on exactly the same committed archive."""
    def __exit__(self, *args):
        self.rollback()
        return False


def probe_connection(path):
    db = sqlite3.connect(path, factory=ProbeConnection)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def run(path):
    encoder = Encoder(EMBEDDING_MODEL)
    entries = documents()[0]
    rows, probes, n, start = write_fixture()
    existing = encoder.cached("retrieval_whole", [a+"\n"+b for a,b in entries])
    vectors = encoder.cached("writes_whole", [a+"\n"+b for a,b in rows])
    store = MemoryStore(path)
    with closing(store.connect()) as db, db:
        for items, matrix in [(rows[:n], vectors[:n]), (entries, existing)]:
            for (title, body), vec in zip(items, matrix, strict=True):
                insert_record(db, title, [], None, body, [title+"\n"+body], [vec])

    elapsed, journals = [], Counter()
    for idx in range(start, len(rows)):
        with patch("memory_db.embed", return_value=[vectors[idx]]):
            before = time.perf_counter()
            r = store.save_entry(*rows[idx])
            elapsed.append(1000*(time.perf_counter()-before))
            journals[r["status"]] += 1
            if r["status"] == "needs_review":
                # Each day is known to be distinct in this synthetic import.
                r = store.save_entry(*rows[idx], separate_token=r["separate_token"])
            if r["status"] != "saved":
                raise ValueError(r)
    print("365 journal writes", dict(journals), "warm median/p95 ms excluding embedding",
          np.round(np.percentile(elapsed[1:], [50, 95]), 2).tolist())

    results = {kind: Counter() for kind in ("repeat", "edit", "different")}
    with patch.object(store, "connect", lambda: probe_connection(path)):
        for idx, target, kind, calibration in probes:
            if calibration:
                continue
            with patch("memory_db.embed", return_value=[vectors[idx]]):
                r = store.save_entry(*rows[idx])
            counts = results[kind]
            counts[r["status"]] += 1
            if kind != "different" and any(hit["memory_id"] == target+1 for hit in r.get("candidates", [])):
                counts["target_found"] += 1
    with closing(store.connect()) as db:
        if db.execute("SELECT count(*) FROM memories").fetchone()[0] != len(entries)+n+365:
            raise RuntimeError("Unexpected change to the proposal bank")
    for kind, counts in results.items():
        print(kind, dict(counts))


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        run(Path(tmp) / "review.sqlite3")
