"""Audit real tool traces and persisted state. Only synthetic fixture text is expected."""
import argparse
from collections import Counter
from contextlib import closing
import json
import sqlite3
from unittest.mock import patch

from life_trial import PHASES, READERS, ROOT, revision_ranking
from memory_db import MemoryStore, QUERY_INSTRUCTION, embed


def audit(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        return list(db.iterdump())


def calls(folder):
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    events = [json.loads(s) for s in (folder / "events.jsonl").read_text(encoding="utf8").splitlines()]
    counts, answers, tokens = Counter(), {}, 0
    for event in events:
        if event["answer"]:
            answers.setdefault(event["case"], event["answer"])
        for name, args, result in event["calls"]:
            counts[name] += 1
            if "error" in result:
                counts["error"] += 1
            if result.get("status") == "needs_review":
                counts["review"] += 1
            for value in ({"name": name, "arguments": args}, result):
                tokens += len(enc.encode(json.dumps(value, ensure_ascii=False, separators=(",", ":"))))
    print(folder.name, dict(counts), tokens, "tokens")
    for i in sorted(answers):
        print(i, answers[i])
    return events


def writes(folder):
    events = calls(folder)
    for phase in PHASES:
        audit(folder / (phase + ".sqlite3"))
    path = folder / "return.sqlite3"
    store = MemoryStore(path)
    ids = {}
    with closing(store.connect()) as db:
        for e in events:
            case = (e["phase"], e["case"])
            for name, args, result in e["calls"]:
                if name != "remember" or result.get("status") not in ("saved", "corrected", "pending", "already_saved"):
                    continue
                mid = result["memory_id"]
                ids[case] = mid
                if result["status"] == "pending":
                    assert db.execute("SELECT body FROM memories WHERE id=? AND status='pending'", (mid,)).fetchone()[0] == args["content"]
                    assert not db.execute("SELECT 1 FROM memory_links WHERE ? IN (source_memory_id,target_memory_id)", (mid,)).fetchone()
                else:
                    row = db.execute("SELECT body FROM entry_versions WHERE memory_id=? AND revision_id=?",
                                     (mid, result["revision_id"])).fetchone()
                    assert row and row[0] == args["content"], case
        print("requests without a successful remember", [(p, i) for p in PHASES for i in range(len(PHASES[p]))
                                                          if (p, i) not in ids])
        print("identities / revisions", tuple(db.execute("SELECT count(distinct memory_id),count(*) FROM entry_versions").fetchone()))
        print("indexed dated values", db.execute("SELECT count(*) FROM revision_vectors").fetchone()[0])
        print("pending", [r[0] for r in db.execute("SELECT title FROM memories WHERE status='pending'")])
    for i, dates in {
        1: {"2021-01-01": "Cardiff", "2023-01-17": "Heath Walk", "2023-01-20": "Cambridge",
            "2024-10-01": "Oxford", "2025-04-01": "Harbour Road"},
        5: {"2022-05-01": "Gull House", "2023-03-18": "Fen Yard", "2023-12-01": "Maple Barn",
            "2024-01-02": "Amber Court", "2025-06-01": "Paper Mill"},
        7: {"2022-06-01": "26", "2023-04-22": "31", "2024-05-01": "37", "2025-06-01": "41", "2099-01-02": "60"},
        8: {"2022-09-01": "Hawthorn", "2023-06-01": "Rowan", "2024-03-01": "Willow", "2025-03-01": "Elm"},
        18: {"2023-05-22": "44", "2023-06-20": "52", "2024-05-06": "61", "2025-04-01": "67"},
    }.items():
        mid = ids.get(("move", i))
        for date, expected in dates.items():
            entry = store.read_entry(mid, valid_at=date) if mid else {}
            if expected.lower() not in entry.get("body", "").lower():
                print("miss", i, date, expected, entry.get("body"))
    return ids


def probes(folder):
    # Query details from past and present values independently of reader choices.
    ids = writes(folder)
    for kind, targets in {
        "details": {1: ["Heath Walk", "Beacon Rise", "Crane Street", "Queens Way", "Harbour Road"],
                    5: ["Gull House", "Fen Yard", "Maple Barn", "Amber Court", "Paper Mill"],
                    8: ["Hawthorn", "Wren Works", "Willow", "Robin Wharf"]},
        "subjects": {1: ["my home address"], 5: ["studio delivery address"], 7: ["darkroom dues"],
                     8: ["darkroom locker"], 18: ["work travel policy"]},
    }.items():
        # The Cardiff backfill may have been stored outside the original identity.
        cases = [(ids["return", 2] if q == "Queens Way" else ids["move", i], q)
                 for i, qs in targets.items() for q in qs]
        texts = [f"Instruct: {QUERY_INSTRUCTION}\nQuery: {q}" for _, q in cases]
        cache = {t: v for i in range(0, len(texts), 8)
                 for t, v in zip(texts[i:i+8], embed(texts[i:i+8]), strict=True)}
        for ranked in (False, True):
            store = MemoryStore(folder / "return.sqlite3")
            with patch("memory_db.embed", lambda batch: [cache[t] for t in batch]), revision_ranking(ranked):
                ranks = []
                for mid, query in cases:
                    hits = store.recall(query, primary_only=True, permanent_ids=True)
                    ranks.append(next((i for i, h in enumerate(hits, 1) if h["memory_id"] == mid), 0))
                print(kind, ranked, ranks, "first", ranks.count(1), "top five", sum(bool(x) for x in ranks))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("writes", "reads", "probes"))
    args = parser.parse_args()
    for label in ("brook", "ridge"):
        folder = ROOT / ("life_" + label)
        if args.mode == "reads":
            original = audit(folder / "return.sqlite3")
            for name in READERS:
                reader = ROOT / (folder.name + "_" + name)
                assert audit(reader / "trial.sqlite3") == original
                calls(reader)
        elif args.mode == "writes":
            writes(folder)
        else:
            probes(folder)
