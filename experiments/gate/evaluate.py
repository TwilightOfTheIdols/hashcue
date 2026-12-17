"""Lock a threshold on validation before scoring the exported classifier."""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

import numpy as np

from compare import calibration, challenge, select, stats
from train import dataset

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from memory_gate import LocalGate


def evaluate(folder):
    data = dataset(folder/"public.jsonl")
    gate = LocalGate(folder/"gate", threshold=.5)
    results = {}
    for name, rows in [("validation", data["validation"]), ("test", data["test"]),
                       ("challenge", list(challenge())),
                       ("blind", list(challenge("blind"))), ("previous", list(calibration()))]:
        scores, times = [], []
        groups, texts, labels = zip(*rows)
        for text in texts:
            start = perf_counter()
            scores.append(gate.probability(text))
            times.append(1000*(perf_counter()-start))
        if name == "validation":
            threshold = select(labels, scores)["threshold"]
            (folder/"gate"/"policy.json").write_text(json.dumps(dict(threshold=threshold)), encoding="utf8")
        m = stats(labels, scores, threshold)
        m.update(length_auc=stats(labels, [len(t.split()) for t in texts], 10)["auc"],
                 median_ms=round(float(np.median(times)), 2), p95_ms=round(float(np.percentile(times,95)), 2))
        if name in ("challenge", "blind"):
            m["correctly_ranked_pairs"] = sum(a>b for a,b in zip(scores[::2], scores[1::2]))
        results[name] = dict(summary=m, records=list(zip(groups, labels, scores, times)))
        print(name, m, flush=True)
    (folder/"local.json").write_text(json.dumps(results,indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    evaluate(parser.parse_args().folder)
