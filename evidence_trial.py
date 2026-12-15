"""Read-only A/B/C trial over copies of a frozen synthetic archive."""
import argparse
import asyncio
from contextlib import closing
import json
import logging
from shutil import copyfile
from unittest.mock import patch

import numpy as np

import memory_chat
from agent_workflow import ROOT, revision_ranking, run
from evidence_cases import CASES, populate
from memory_db import MemoryStore, QUERY_INSTRUCTION, decode_vector, embed, unit_vector
from memory_safety import single_query_identifier


GROUPS = {"elm": "baseline", "fir": "previous", "oak": "evidence",
          "lake": "previous", "bank": "evidence", "reed": "baseline"}
ISOLATED = {"sand": ("baseline", 4), "rock": ("ranking", 4),
            "spray": ("baseline", 12), "wave": ("ranking", 12)}
SECOND = (12, 3, 5, 14, 9, 2, 7, 1, 10, 4, 13, 6, 15, 11, 8, 0)


def order(label):
    if label in ISOLATED:
        return [ISOLATED[label][1]]
    return SECOND if label in ("lake", "bank", "reed") else range(len(CASES))


def excerpt(body):
    return body if len(body) <= 240 else body[:239] + "…"


def previous(store, result):
    rid = result.get("previous_revision_id")
    if rid is not None:
        prior = store.read_entry(result["memory_id"], revision_id=rid)
        if prior.get("body"):
            result["previous_body"] = excerpt(prior["body"])
    return result


def index_snapshot(store, path):
    """One vector per revision. Reuse ordinary note cues, embed dated values once."""
    with closing(store.connect()) as db:
        rows = db.execute("""
            SELECT v.memory_id, v.revision_id, v.title, v.body, c.vector
            FROM entry_versions v JOIN memories m ON m.id=v.memory_id
            LEFT JOIN note_versions n ON n.memory_id=v.memory_id AND n.revision_id=v.revision_id
            LEFT JOIN cues c ON c.memory_id=n.revision_id AND c.section_id IS NULL AND c.source IS NULL
            WHERE m.status='active' ORDER BY v.memory_id,v.recorded_at
        """).fetchall()
    missing = [f"{r['title']}\n{r['body']}" for r in rows if r["vector"] is None]
    extra = iter([unit_vector(v) for i in range(0, len(missing), 8) for v in embed(missing[i:i+8])])
    vectors = [decode_vector(r["vector"]) if r["vector"] is not None else next(extra) for r in rows]
    np.savez(path, ids=[(r[0], r[1]) for r in rows], vectors=np.asarray(vectors, dtype="<f4"))


class Evidence:
    """Only for the fixed universal trial fixture. Never reuse a snapshot after a write."""
    def __init__(self, store, path):
        self.store = store
        with np.load(path) as f:
            self.ids = f["ids"].tolist()
            self.vectors = f["vectors"]

    def search(self, query, preview=True):
        vector = unit_vector(embed([f"Instruct: {QUERY_INSTRUCTION}\nQuery: {query}"])[0])
        scores = self.vectors @ np.asarray(vector, dtype="<f4")
        matches, seen = [], set()
        for index in np.argsort(-scores, kind="stable"):
            mid, rid = self.ids[index]
            if mid in seen:
                continue
            current = self.store.read_entry(mid, history=True)
            if current.get("status") == "unknown":
                seen.add(mid)
                continue
            eligible = [r for r in current["history"] if r["valid_from"] <= current["valid_from"]]
            if not any(r["revision_id"] == rid for r in eligible):
                continue
            seen.add(mid)
            hit = {k: current[k] for k in ("memory_id", "title", "version", "versions")}
            # Bound the response to one pair even for long histories and broad queries.
            if preview and not matches:
                old = {r["revision_id"]: r for r in eligible if r["revision_id"] != current["revision_id"]}
                if old:
                    best = max((i for i, (m, r) in enumerate(self.ids) if m == mid and r in old),
                               key=scores.__getitem__)
                    row = old[self.ids[best][1]]
                    hit["current"] = excerpt(current["body"])
                    hit["earlier"] = {k: row[k] for k in ("revision_id", "valid_from", "valid_until",
                                                           "corrected_by") if row.get(k) is not None}
                    hit["earlier"]["body"] = excerpt(row["body"])
            matches.append(hit)
            if len(matches) == 5:
                break
        return {"matches": matches}


def seed(folder):
    folder.mkdir(parents=True)
    store = MemoryStore(folder / "trial.sqlite3")
    populate(store)
    index_snapshot(store, folder / "snapshot.npz")


def copies(folder, labels):
    for label in labels:
        dest = ROOT / ("evidence_" + label)
        dest.mkdir()
        copyfile(folder / "trial.sqlite3", dest / "trial.sqlite3")
        (dest / "config.json").write_text(json.dumps({"interface": "universal"}))


async def agent(args, folder):
    args.run = "evidence_" + args.label
    store = MemoryStore(ROOT / args.run / "trial.sqlite3")
    arm = GROUPS.get(args.label) or ISOLATED[args.label][0]
    evidence = Evidence(store, folder / "snapshot.npz") if arm in ("evidence", "ranking") else None
    original = memory_chat.memory_call

    async def call(session, name, arguments):
        if evidence and name == "recall" and set(arguments) == {"query"}:
            query = arguments["query"]
            if isinstance(query, str) and query.strip() and not single_query_identifier(query, query):
                return evidence.search(query.strip(), preview=arm == "evidence")
        result = await original(session, name, arguments)
        if arm == "previous" and name == "read" and set(arguments) == {"memory_id"}:
            return previous(store, result)
        return result

    with revision_ranking(False), patch.object(memory_chat, "memory_call", call):
        await run(args, scenarios={"read": [CASES[i][1] for i in order(args.label)]}, phase_name="read")


if __name__ == "__main__":
    logging.disable(logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seed", "agent"))
    parser.add_argument("label", nargs="?", choices=GROUPS.keys() | ISOLATED.keys())
    args = parser.parse_args()
    folder = ROOT / "evidence_setup"
    if args.mode == "seed":
        seed(folder)
        copies(folder, [*GROUPS, *ISOLATED])
    elif args.label:
        asyncio.run(agent(args, folder))
    else:
        parser.error("Specify a reader label.")
