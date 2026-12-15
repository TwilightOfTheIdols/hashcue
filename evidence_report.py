"""Replay fixed search probes or audit and price the read-only Luna traces."""
import argparse
from contextlib import closing
import json
from unittest.mock import patch

from agent_workflow import ROOT, revision_ranking
from evidence_trial import Evidence, GROUPS, ISOLATED, order
from memory_db import MemoryStore, QUERY_INSTRUCTION, embed


# All probes ask for one identity. None carry a literal ID or a date hint.
PROBES = {
    "dated value": {
        "Finch dispatch": ["Oriole House kits", "56 Bridge Lane", "Acorn Yard"],
        "Community access": ["Whimbrel Lodge locker", "Mayfly Mill locker", "Badger Barn locker",
                             "Echo Court locker", "borrowing desk at the Mill"],
        "North kiln service": ["$280 kiln bill"],
        "Juniper membership": ["$57 monthly dues"],
        "Rowan travel": ["$55 per day travel"],
    },
    "ordinary value": {
        "Loom printers": ["Aspen Press proof", "Silver Type contact", "Sam at Valley Print"],
        "Canal storage": ["backup drive under cobalt vase", "drive behind clock"],
        "Dockside rehearsal": ["practice at 17:30", "18:15 rehearsal"],
    },
    "subject": {title: [title] for title in ("Finch dispatch", "Community access",
                "North kiln service", "Juniper membership", "Rowan travel", "Loom printers",
                "Canal storage", "Dockside rehearsal")},
}


def probes(folder):
    store = MemoryStore(folder / "trial.sqlite3")
    view = Evidence(store, folder / "snapshot.npz")
    for category, group in PROBES.items():
        cases = [(title, q) for title, queries in group.items() for q in queries]
        texts = [f"Instruct: {QUERY_INSTRUCTION}\nQuery: {q}" for _, q in cases]
        vectors = {t: v for i in range(0, len(texts), 8)
                   for t, v in zip(texts[i:i+8], embed(texts[i:i+8]), strict=True)}
        ranks = []
        def cached(batch):
            return [vectors[t] for t in batch]
        with revision_ranking(False), patch("memory_db.embed", cached), patch("evidence_trial.embed", cached):
            for title, q in cases:
                results = (store.recall(q, primary_only=True, permanent_ids=True), view.search(q)["matches"])
                rank = [next((i for i, hit in enumerate(hits, 1) if hit["title"] == title), 0)
                        for hits in results]
                print(q, *rank)
                ranks.append(rank)
        for name, group_ranks in zip(("base", "evidence"), zip(*ranks), strict=True):
            print(category, name, "top1", group_ranks.count(1), "top5", sum(bool(i) for i in group_ranks),
                  "of", len(cases))


def audit(folder):
    store = MemoryStore(folder / "trial.sqlite3")
    with closing(store.connect()) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        return list(db.iterdump())


def traces(folder):
    import tiktoken
    enc = tiktoken.get_encoding("o200k_base")
    original = audit(folder)
    for label, group in {**GROUPS, **{k: v[0] for k, v in ISOLATED.items()}}.items():
        dest = ROOT / ("evidence_" + label)
        assert audit(dest) == original, label
        events = [json.loads(line) for line in (dest / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        calls = [c for e in events for c in e["calls"]]
        answers = [(order(label)[e["case"]], e["answer"]) for e in events if e["answer"]]
        assert {i for i, a in answers} == set(order(label)), label
        first = {}
        for i, answer in answers:
            if i in first:
                print("resubmission", i, answer)
            first.setdefault(i, answer)
        for i, answer in sorted(first.items()):
            print(i, answer)
        tokens = sum(len(enc.encode(json.dumps(value, ensure_ascii=False, separators=(",", ":"))))
                     for name, args, response in calls for value in ({"name": name, "arguments": args}, response))
        print(label, group, "recalls", sum(n == "recall" for n, _, _ in calls),
              "reads", sum(n == "read" for n, _, _ in calls),
              "history", sum(bool(a.get("history")) for _, a, _ in calls),
              "previous", sum("previous_body" in r for _, _, r in calls),
              "earlier", sum(any("earlier" in m for m in r.get("matches", [])) for _, _, r in calls),
              "errors", sum("error" in r for _, _, r in calls), "tokens", tokens)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("probes", "traces"))
    args = parser.parse_args()
    (probes if args.mode == "probes" else traces)(ROOT / "evidence_setup")
