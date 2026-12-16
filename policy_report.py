"""Offline score and token estimates for completed policy runs."""
from collections import Counter
import json
import os
import sys

from memory_auto import NO_SAVE
from passive_report import audit, match
from policy_read import ANSWER, GUIDE, QUERY, automatic_rows, questions
from policy_trial import ARMS, DATA, POINTS, ROOT, SIZES, compact, instructions, messages


# Statements which can replace one another in the story, including repeats.
CHAINS = [
    (0, 60, 160), (2, 30, 144), (4, 170), (6, 62, 162), (8, 64, 164),
    (10, 80, 182), (12, 100, 200), (14, 46, 120, 220), (16, 84, 180),
    (22, 106, 204), (24, 82, 184), (28, 124, 226), (34, 140), (40, 94), (42, 146),
    (44, 122), (50, 102, 202), (52, 142, 224), (54, 104, 192), (70, 130),
    (92, 126, 210), (112, 188), (208, 230),
]


def identity(key):
    for chain in CHAINS:
        if (key.endswith("a") or key == "34b") and int(key[:-1]) in chain:
            return str(chain[0]) + "a"
    return key


def multi_topic(covered):
    start = total = complete = 0
    for size in SIZES * 12:
        sources = {i for i in range(start, start+size) if DATA[i][3]}
        start += size
        if len(sources) >= 2:
            total += 1
            complete += sources <= covered
    return complete, total


def score_writes(folder, events, detail=False):
    last, ids, counts, previous = {}, {}, Counter(), {}
    for month in POINTS:
        rows = audit(folder, month)
        assert previous.items() <= rows.items()
        previous = rows
        for e in events:
            if not month-3 < e["month"] <= month:
                continue
            labels, _ = messages(e["month"])
            for key, r in e["results"].items():
                last[key] = r["status"]
                counts[r["status"]] += 1
                if "revision_id" not in r:
                    continue
                mid = r["memory_id"]
                assert rows[mid, r["revision_id"]] == labels[key]
                if mid in ids and identity(ids[mid]) != identity(key):
                    counts["mismerge"] += 1
                    if detail:
                        print("merge", ids[mid], key, labels[key])
                ids[mid] = key
        print(month, "IDs", len(ids), "revisions", len(rows))
    useful = {str(i)+chr(96+j) for i, (_, _, _, wanted) in enumerate(DATA) for j in wanted}
    saved = {k for k, v in last.items() if v in ("saved", "already_saved", "corrected")}
    unwanted = sorted(saved-useful, key=lambda k: int(k[:-1]))
    covered = {int(k[:-1]) for k in saved & useful}
    print("Multi-source coverage", multi_topic(covered))
    print("useful sentences", len(saved & useful), "/", len(useful),
          "sources", len(covered), "unwanted", len(unwanted),
          "private content", [k for k in unwanted if NO_SAVE.search(DATA[int(k[:-1])][2])
                              and ("Off the record" in DATA[int(k[:-1])][2] or k.endswith("b"))])
    if detail:
        print("unwanted", unwanted)
    print(counts)

def score_reads(folder, detail=False, fixed=False):
    total, mistakes = Counter(), Counter()
    for month in POINTS:
        trace, answers = read_run(folder, month)
        if fixed:
            answers = json.loads((folder / f"fixed{month}.json").read_text(encoding="utf8"))
            trace["evidence"] = automatic_rows(folder, month)
        else:
            queries = [q for q in trace["queries"] if q]
            print("lookups", len(queries), "unique", len(set(queries)), "history",
                  sum(q.startswith("*") for q in queries))
        score = Counter()
        for i, ((kind, _, gold), rows, a) in enumerate(zip(
                questions(month), trace["evidence"], answers, strict=True)):
            abstain = a.strip().lower().rstrip(".") == "unknown"
            grounded = gold and any(match(gold, text) for row in rows for text in row)
            if (gold is None and abstain) or (grounded and match(gold, a)):
                score[kind] += 1
            else:
                mistakes["unknown" if abstain else "wrong"] += 1
                if detail:
                    print("miss", month, i, gold, a, rows)
        print(month, sum(score.values()), score)
        total.update(score)
    print("total", sum(total.values()), total, mistakes)


def read_run(folder, month):
    def read(key):
        return json.loads((folder / f"{key}{month}.json").read_text(encoding="utf8"))
    return read("queries"), read("answers")


def automatic(folder):
    from memory_auto import MemoryHarness
    from memory_db import MemoryStore
    from policy_read import write
    path = folder / "automatic.json"
    if not path.exists():
        baseline = []
        for m in POINTS:
            harness = MemoryHarness(MemoryStore(folder / f"{m}.sqlite3"), "unused")
            baseline.append([[r["current"] for r in harness.context(q)] for _, q, _ in questions(m)])
        write(path, baseline)
    return json.loads(path.read_text(encoding="utf8"))


def compare_evidence(folder):
    """Compare retrieval on the same snapshots without changing or rescoring the answers."""
    counts = Counter()
    for m, auto in zip(POINTS, automatic(folder), strict=True):
        trace, _ = read_run(folder, m)
        for (_, _, gold), texts, rows in zip(questions(m), auto, trace["evidence"], strict=True):
            if gold:
                counts["automatic"] += any(match(gold, t) for t in texts)
                counts["query_current"] += any(match(gold, r[-1]) for r in rows)
                counts["query_all"] += any(match(gold, t) for r in rows for t in r)
    print("Evidence out of 88", counts)


def cost(folder, events, tokens):
    # Estimate marginal visible text over an ordinary answer, with each message counted once.
    arm = folder.name
    counts = Counter()
    counts["write_instructions"] = 4*tokens(instructions(arm))
    for month in range(1, 13):
        _, turns = messages(month)
        labeled = "\n".join(f"{i} {t}" for i, t in enumerate(turns, 1))
        plain = "\n".join(t for _, _, t, _ in DATA[20*(month-1):20*month])
        counts["write_prompt"] += tokens(labeled) - (0 if arm == "ash" else tokens(plain))
    calls = Counter()
    for e in events:
        action = {k:v for k,v in e["action"].items() if k != "answers"}
        counts["write_actions"] += tokens(compact(action))
        counts["write_results"] += tokens(compact(e["output"]))
        calls.update(name for name, _, _ in e["calls"])
    print("ingest MCP", calls, "batches", len(events))
    print("ingest tokens", counts, sum(counts.values()))
    calls.clear()
    counts.clear()
    for month in POINTS:
        qs = [q for _, q, _ in questions(month)]
        trace, _ = read_run(folder, month)
        counts["read_instructions"] += tokens(GUIDE[arm]+QUERY)+tokens(ANSWER)
        counts["search"] += tokens(compact(trace["queries"]))
        if arm == "ash":
            counts["handoff"] += tokens(compact(list(zip(qs, trace["evidence"], strict=True))))
        else:
            counts["evidence"] += tokens(compact(trace["evidence"]))
        calls.update(name for name, _, _ in trace["calls"])
    print("probes MCP", calls)
    print("probe tokens", counts, sum(counts.values()))


if __name__ == "__main__":
    encoder = None
    if "--tokens" in sys.argv:
        local = ROOT.parent / "token-tools"
        if local.is_dir():
            sys.path.insert(0, str(local))
            os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(local/"cache"))
        import tiktoken
        encoder = tiktoken.get_encoding("o200k_base")
    for arm in ARMS:
        folder = ROOT / arm
        print(arm)
        events = list(map(json.loads, (folder/"log.jsonl").read_text(encoding="utf8").splitlines()))
        assert [e["month"] for e in events if e["output"]["state"]=="done"] == list(range(1, 13))
        score_writes(folder, events, "--detail" in sys.argv)
        if "--writes" not in sys.argv:
            score_reads(folder, "--detail" in sys.argv)
            if "--baseline" in sys.argv:
                compare_evidence(folder)
                if (folder / "fixed12.json").exists():
                    print("Fixed retrieval")
                    score_reads(folder, "--detail" in sys.argv, fixed=True)
            if encoder:
                cost(folder, events, lambda s: len(encoder.encode(s)))
