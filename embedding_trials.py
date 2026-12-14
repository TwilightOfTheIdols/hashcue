"""Paired embedding trials on synthetic fixtures. Never open the user's memory store."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
import time
from urllib.request import urlopen

import numpy as np

from holdout_data import background, fixture
from memory_db import QUERY_INSTRUCTION
from memory_safety import identifiers
from ollama_local import OLLAMA_URL, post_ollama
from vector_index import AliasLookup


ROOT = Path(__file__).resolve().parent / ".stress" / "embedding_trials"
MODELS = ("qwen3-embedding:4b", "qwen3-embedding:0.6b")
BATCH = 48


def documents(count=3000):
    corpus, questions = fixture()
    if count < len(corpus):
        raise ValueError("Include all labelled documents.")
    corpus += [background(i) for i in range(count - len(corpus))]
    random.Random(198_239).shuffle(corpus)
    rows = [(title, "\n".join(f"{k}: {v}" for k, v in sections.items()))
            for _, title, sections, _ in corpus]
    aliases = AliasLookup()
    for i, (_, _, _, extra) in enumerate(corpus):
        if extra:
            aliases.add(i, extra[1])
    return rows, {r[0]: i for i, r in enumerate(corpus) if r[0]}, aliases, questions


def api(route):
    with urlopen(OLLAMA_URL + "/api/" + route, timeout=15) as response:
        return json.load(response)["models"]


def request(model, texts):
    data = post_ollama("/api/embed", {"model": model, "input": texts, "truncate": False,
                                       "options": {"num_ctx": 2048}}, timeout=180)
    matrix = np.asarray(data["embeddings"], dtype=np.float32)
    if matrix.ndim != 2 or matrix.shape[0] != len(texts):
        raise ValueError("Unexpected number of embeddings")
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    if not np.isfinite(norms).all() or (norms == 0).any():
        raise ValueError("Invalid embedding")
    return matrix / norms


class Encoder:
    def __init__(self, model):
        self.model = model
        tag = next(r for r in api("tags") if r["name"] == model)
        self.digest = tag["digest"]
        self.folder = ROOT / self.digest
        self.folder.mkdir(parents=True, exist_ok=True)

    def cached(self, name, texts):
        fingerprint = sha256(json.dumps(texts).encode()).hexdigest()[:20]
        folder = self.folder / f"{name}-{fingerprint}"
        folder.mkdir(exist_ok=True)
        blocks = []
        start = time.perf_counter()
        for i in range(0, len(texts), BATCH):
            part = texts[i:i+BATCH]
            path = folder / f"{i}-{len(part)}.npy"
            if path.exists():
                block = np.load(path, allow_pickle=False)
            else:
                block = request(self.model, part)
                with path.with_suffix(".tmp").open("wb") as f:
                    np.save(f, block, allow_pickle=False)
                path.with_suffix(".tmp").replace(path)
                if i % (BATCH*10) == 0 or i+len(part) == len(texts):
                    print(self.model, name, i+len(part), "/", len(texts),
                          round(time.perf_counter()-start, 1), "s", flush=True)
            blocks.append(block)
        return np.vstack(blocks)

    def encode_rows(self, prefix, rows):
        return {field: self.cached(prefix+"_"+field, texts) for field, texts in (
            ("whole", [a+"\n"+b for a,b in rows]), ("title", [a for a,_ in rows]),
            ("body", [b for _,b in rows]))}


def prepare(enc, count):
    rows, keys, aliases, questions = documents(count)
    prompts = [f"Instruct: {QUERY_INSTRUCTION}\nQuery: {q.text}" for q in questions]
    qvec = enc.cached("questions", prompts)
    matrix = enc.encode_rows("retrieval", rows)
    return matrix, qvec, keys, aliases, questions


def score_retrieval(matrix, qvec, keys, aliases, questions):
    """Single query vector for either index, with the same literal alias priority as universal recall."""
    sims = {k: (qvec @ v.T) for k, v in matrix.items()}
    reports = {}
    for policy, scores in (("whole", sims["whole"]), ("split", (sims["title"]+sims["body"])/2)):
        ranks, hits = {}, Counter()
        for q, row in zip(questions, scores, strict=True):
            preferred = np.zeros(len(row), dtype=np.int8)
            preferred[list(aliases.find(q.text))] = -1
            order = np.lexsort((-row, preferred))
            gold = {keys[key] for key in q.gold}
            ranks[q.key] = [int(i)+1 for i in order[:5]]
            if not gold:
                continue
            hits["answerable"] += 1
            hits["first"] += int(order[0] in gold)
            for k in (3, 5, 10):
                hits[f"complete_{k}"] += int(gold.issubset(order[:k]))
            if not gold.issubset(order[:5]):
                hits["miss_" + q.family] += 1
        reports[policy] = {"retrieval": dict(hits), "rankings": ranks}
    return reports


def write_fixture():
    from embedding_cases import CALIBRATION, TEST
    from year_sim import journal
    groups = CALIBRATION + TEST
    rows = [g[0] for g in groups]
    probes = []
    for i, group in enumerate(groups):
        for kind, proposal in zip(("repeat", "edit", "different"), group[1:], strict=True):
            probes.append((len(rows), i, kind, i < len(CALIBRATION)))
            rows.append(proposal)
    start = len(rows)
    rows.extend(journal(i)[1:] for i in range(1, 366))
    return rows, probes, len(groups), start


def candidate_scores(matrix, writes, n, journal_start, *, twins=False):
    """Rank each independent write against the originals, background and journal.
    For daily events, use only preceding days plus originals and background.
    """
    components = {}
    for k, arr in writes.items():
        # In the crowded condition, include each group's independent third proposal
        # as a pre-existing near twin. Only the repeat and edit rows are evaluated.
        distractors = arr[n+2:journal_start:3] if twins else arr[:0]
        bank = np.vstack((arr[:n], matrix[k], distractors, arr[journal_start:]))
        scores = arr[n:] @ bank.T
        journal_scores = scores[journal_start-n:, n+len(matrix[k])+len(distractors):]
        journal_scores[np.triu_indices(len(journal_scores))] = -np.inf
        components[k] = scores
    return {"whole": components["whole"], "split": (components["title"]+components["body"])/2}


def crowded_report(scores, probes, n):
    report = {}
    for role in ("repeat", "edit"):
        ranks = {}
        for i, target, kind, train in probes:
            if train or role != kind:
                continue
            order = np.argsort(-scores[i-n], kind="stable")
            ranks[target+1] = int(np.where(order == target)[0][0]) + 1
        report[role] = {"top1": sum(rank == 1 for rank in ranks.values()),
                        "top3": sum(rank <= 3 for rank in ranks.values()), "ranks": ranks}
    return report


def proposal_report(scores, probes, n, journal_start, rows, background_rows):
    # Preserve candidate ranking. Conflicting IDs only veto treating a proposed
    # write as redundant. A changed code could still be an intentional edit.
    bank = rows[:n] + background_rows + rows[journal_start:]

    def conflict(index, winner):
        a = identifiers(" ".join(rows[index]))
        b = identifiers(" ".join(bank[winner]))
        return bool(a and b and a != b)

    results = []
    for index, expected, kind, calibration in probes:
        row = scores[index-n]
        winner = int(row.argmax())
        rank = int(np.where(np.argsort(-row, kind="stable") == expected)[0][0]) + 1 if kind != "different" else None
        results.append(dict(case=expected+1, kind=kind, calibration=calibration, winner=winner,
                            rank=rank, correct=winner == expected and kind != "different",
                            conflict=conflict(index, winner),
                            similarity=float(row[winner])))
    for day, row in enumerate(scores[journal_start-n:], start=1):
        results.append(dict(case=day, kind="journal", calibration=day <= 60, winner=int(row.argmax()),
                            conflict=conflict(journal_start+day-1, int(row.argmax())),
                            rank=None, correct=False, similarity=float(row.max())))
    return results


def summarize_writes(results):
    test = [r for r in results if not r["calibration"]]
    # Calibrate solely against separate examples. Merging an edit would drop the new information.
    unsafe = [r["similarity"] for r in results if r["calibration"]
              and not (r["kind"] == "repeat" and r["correct"])]
    threshold = float(np.nextafter(max(unsafe), np.inf))
    report = {"threshold": threshold}
    for kind in ("repeat", "edit"):
        examples = [r for r in test if r["kind"] == kind]
        report[kind] = {"count": len(examples), "top1": sum(r["correct"] for r in examples),
                        "top3": sum(r["rank"] <= 3 for r in examples)}
    for name, cutoff in (("fixed", 0.84), ("calibrated", threshold), ("id_veto", 0.84)):
        flagged = [r for r in test if r["similarity"] >= cutoff and not (name == "id_veto" and r["conflict"])]
        counts = Counter(r["kind"] if r["kind"] != "repeat" or r["correct"] else "wrong_target"
                         for r in flagged)
        report[name] = {**{k: counts[k] for k in ("repeat", "edit", "different", "journal", "wrong_target")},
                        "false_merges": len(flagged) - counts["repeat"]}
    # Threshold-free pair discrimination, including challenging pairs where the title is identical.
    positives = [r["similarity"] for r in test if r["kind"] == "repeat" and r["correct"]]
    for kind in ("edit", "different", "journal"):
        negatives = [r["similarity"] for r in test if r["kind"] == kind]
        outcomes = [int(p > m) + 0.5*int(p == m) for p in positives for m in negatives]
        report["auc_vs_" + kind] = round(float(np.mean(outcomes)), 3) if outcomes else None
    return report


def timings(enc, rows, queries):
    """Warm client round trips. Split writes send both inputs in one HTTP call."""
    elapsed = {"whole": [], "split": [], "query": []}
    request(enc.model, [queries[0].text])
    for i in range(24):
        title, body = rows[i*7 % len(rows)]
        jobs = [("whole", [title+"\n"+body]), ("split", [title, body]),
                ("query", [f"Instruct: {QUERY_INSTRUCTION}\nQuery: {queries[i].text}"])]
        for k, inputs in jobs[i%3:]+jobs[:i%3]:
            start = time.perf_counter()
            request(enc.model, inputs)
            elapsed[k].append((time.perf_counter()-start)*1000)
    loaded = next(r for r in api("ps") if r["name"] == enc.model)
    return {"vram_bytes": loaded["size_vram"], "samples": 24, "ms": {
        k: {"median": round(float(np.median(v)), 2), "p95": round(float(np.percentile(v, 95)), 2)}
        for k,v in elapsed.items()}}


def review_cases(rows, probes, n, journal_start, background_rows, scores):
    """Create shuffled read-only review prompts without labels, scores or fixture IDs."""
    rng = random.Random(1731)
    bank = rows[:n] + background_rows + rows[journal_start:]
    items = [(i, target, kind) for i, target, kind, train in probes if not train]
    items += [(journal_start+d, None, "journal") for d in rng.sample(range(60, 365), 20)]
    rng.shuffle(items)
    prompts, gold = [], []
    for i, target, kind in items:
        top = np.argsort(-scores[i-n], kind="stable")[:3].tolist()
        prompts.append({"proposal": rows[i], "candidates": [bank[j] for j in top]})
        if kind in ("different", "journal"):
            answer = "new"
        elif target in top:
            answer = kind + str(top.index(target)+1)
        else:
            answer = "missing"
        gold.append({"kind": kind, "answer": answer, "index": i})
    return prompts, gold


def save_review(enc, count, prompts, gold):
    for name, data in (("review", prompts), ("key", gold)):
        path = enc.folder / f"{name}-{count}.jsonl"
        path.write_text("".join(json.dumps(row, ensure_ascii=False)+"\n" for row in data), encoding="utf-8")


def score_review(gold, answers):
    """Grade actions and target IDs together, including any abstentions."""
    counts = Counter()
    for expected, decision in zip(gold, answers, strict=True):
        if decision not in ("new", "review", "repeat1", "repeat2", "repeat3", "edit1", "edit2", "edit3"):
            raise ValueError(f"Invalid review decision: {decision}")
        if decision == expected["answer"]:
            counts[expected["kind"]] += 1
            counts["correct"] += 1
        elif decision.startswith(("edit", "repeat")):
            counts["wrong_edit_or_repeat"] += 1
        else:
            counts[decision + "_instead"] += 1
    return dict(counts)


def evaluate(model, count):
    enc = Encoder(model)
    matrix, qvec, keys, aliases, questions = prepare(enc, count)
    reports = score_retrieval(matrix, qvec, keys, aliases, questions)
    rows, probes, n, journal_start = write_fixture()
    writes = enc.encode_rows("writes", rows)
    background_rows = documents(count)[0]
    crowded = candidate_scores(matrix, writes, n, journal_start, twins=True)
    for policy, scores in candidate_scores(matrix, writes, n, journal_start).items():
        proposals = proposal_report(scores, probes, n, journal_start, rows, background_rows)
        if policy == "whole":
            save_review(enc, count, *review_cases(rows, probes, n, journal_start, background_rows, scores))
        report = reports[policy]
        report["proposals"] = proposals
        report["crowded"] = crowded_report(crowded[policy], probes, n)
        report["writes"] = summarize_writes(proposals)
        report["bytes_per_record"] = matrix["whole"].shape[1] * (8 if policy == "split" else 4)
        print(policy, report["retrieval"], report["writes"], flush=True)
    perf = timings(enc, rows, questions)
    print(model, perf, flush=True)
    output = {"model": model, "digest": enc.digest, "documents": count, "performance": perf, "policies": reports}
    (enc.folder / f"report-{count}.json").write_text(json.dumps(output, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--count", type=int, default=3000)
    args = parser.parse_args()
    for name in ([args.model] if args.model else MODELS):
        evaluate(name, args.count)
