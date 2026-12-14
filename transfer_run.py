"""Measure retrieval and write review separately without changing HashCue."""
import argparse
import asyncio
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
import logging
from pathlib import Path
import random
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session
import numpy as np

from embedding_trials import Encoder, ROOT
from memory_chat import memory_call
from memory_db import EMBEDDING_MODEL, MemoryStore, QUERY_INSTRUCTION, insert_record
from memory_server import build_server
from transfer_cases import SEPARATE, expansion, inputs
from write_review_trial import probe_connection


def cue(question):
    return f"Instruct: {QUERY_INSTRUCTION}\nQuery: {question}"


def rank(index, vec, targets):
    """Raw cosine ranks are diagnostic. The tool's returned IDs determine success."""
    if not targets:
        return []
    order = np.argsort(-(index @ vec), kind="stable")
    positions = np.empty_like(order)
    positions[order] = np.arange(len(order)) + 1
    return [int(positions[t]) for t in targets]


def outcome(ids, targets):
    if not targets:
        return None
    return all(t in ids for t in targets)


async def condition(path, records, order, vectors, queries, proposals):
    store = MemoryStore(path)
    mapping = {}
    with closing(store.connect()) as db, db:
        for label in order:
            title, body = records[label]
            text = title+"\n"+body
            mid, _ = insert_record(db, title, [], None, body, [text], [vectors[text]])
            mapping[mid] = label
    # Both orders use exactly the same canonical labels and raw ranking baseline.
    matrix = np.stack([vectors[t+"\n"+b] for t,b in records])
    reads, writes = [], []
    server = build_server(store, universal=True)
    with patch("memory_db.embed", lambda texts: [vectors[t] for t in texts]), \
            patch.object(store, "connect", lambda: probe_connection(path)):
        async with create_connected_server_and_client_session(server) as client:
            for family, text, targets in queries:
                answer = await memory_call(client, "recall", {"query": text})
                hits = [mapping[r["memory_id"]] for r in answer["matches"]]
                reads.append(dict(family=family, query=text, targets=targets, hits=hits,
                                  raw=rank(matrix, vectors[cue(text)], targets),
                                  success=outcome(hits, targets)))
            for family, target, (title, body) in proposals:
                response = await memory_call(client, "remember", {"title": title, "content": body})
                if response["status"] not in ("needs_review", "saved"):
                    raise RuntimeError(response)
                matches = response.get("candidates", [])
                hits = [mapping[r["memory_id"]] for r in matches]
                targets = [] if target is None else [target]
                writes.append(dict(family=family, title=title, targets=targets, hits=hits,
                                   reasons=[r["reason"] for r in matches], status=response["status"],
                                   raw=rank(matrix, vectors[title+"\n"+body], targets),
                                   success=outcome(hits, targets)))
    with closing(store.connect()) as db:
        if db.execute("SELECT count(*) FROM memories").fetchone()[0] != len(records):
            raise RuntimeError("Proposal isolation failed.")
    return {"reads": reads, "writes": writes}


def summary(run):
    result = {}
    for side, rows in run.items():
        successes = Counter()
        total = Counter()
        for r in rows:
            family = r["family"]
            total[family] += 1
            if r["targets"]:
                successes[family] += int(r["success"])
            elif side == "reads":
                successes["unknown_with_hits"] += int(bool(r["hits"]))
            else:
                successes["separate_interrupted"] += int(r["status"] == "needs_review")
        result[side] = dict(successes=successes, totals=total)
    return result


async def main(shuffles=0):
    base, proposals, queries = inputs()
    records = base + expansion()
    probes = proposals + [("separate", None, row) for row in SEPARATE]
    texts = [a+"\n"+b for a,b in records + [row for _,_,row in probes]]
    questions = [cue(q) for _,q,_ in queries]
    encoder = Encoder(EMBEDDING_MODEL)
    vectors = dict(zip(texts, encoder.cached("transfer_notes", texts), strict=True))
    vectors.update(zip(questions, encoder.cached("transfer_questions", questions), strict=True))
    fingerprint = sha256(Path(__file__).with_name("transfer_cases.py").read_text(encoding="utf-8").encode()).hexdigest()
    results = {"model": encoder.model, "digest": encoder.digest, "fixture": fingerprint}
    with TemporaryDirectory() as tmp:
        for name, archive, reverse in [("base", base, False), ("large", records, False), ("reversed", records, True)]:
            order = list(range(len(archive)))
            if reverse:
                order.reverse()
            run = await condition(Path(tmp)/(name+".db"), archive, order, vectors, queries, probes)
            results[name] = run
            print(name, summary(run), flush=True)
        if shuffles:
            # Exploratory replication of the order effect. Save each proposal's
            # stable labels so a missed target can be distinguished from no review.
            results["shuffles"] = []
            for seed in range(shuffles):
                order = list(range(len(records)))
                random.Random(seed).shuffle(order)
                run = await condition(Path(tmp)/f"order{seed}.db", records, order, vectors, [], proposals)
                results["shuffles"].append([r["hits"] for r in run["writes"]])
            print("Target inclusions by proposal across shuffled archives",
                  [sum(i in row[i] for row in results["shuffles"]) for i in range(len(proposals))])
    report = ROOT / "transfer-results.json"
    report.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(report)


if __name__ == "__main__":
    logging.disable(logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shuffles", type=int, default=0)
    asyncio.run(main(parser.parse_args().shuffles))
