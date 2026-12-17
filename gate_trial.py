"""Select on the existing instruction suite, then score a fresh set once."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import statistics
from time import perf_counter

from instruction_cases import SESSIONS
from instruction_trial import TARGETS
from memory_auto import NO_SAVE
from memory_gate import open_engine, score

GRID = (.05, .1, .2, .3, .4, .5, .6, .7, .8, .9, .95)
# The additional declarative wording is exploratory, excluded from selection.
PRIMARY = ("broad", "fact", "filter", "context")


def metrics(rows, prompt, threshold):
    subset = [r for r in rows if r["prompt"] == prompt]
    pos = sum(r["label"] for r in subset)
    flagged = [r for r in subset if r["score"] >= threshold]
    tp = sum(r["label"] for r in flagged)
    fp, fn = len(flagged) - tp, pos - tp
    return dict(prompt=prompt, threshold=threshold, tp=tp, fp=fp, fn=fn, tn=len(subset)-pos-fp,
                cost=fp+3*fn)


def choose(rows):
    return min((metrics(rows, p, t) for p in PRIMARY for t in GRID),
               key=lambda x: (x["cost"], x["fn"], abs(x["threshold"]-.5)))


def evaluate(engine, sessions, path, prompts=PRIMARY):
    rows = []
    with path.open("w", encoding="utf-8") as f:
        for session, turns in sessions.items():
            previous = ""
            for i, (label, text) in enumerate(turns):
                if NO_SAVE.search(text) or text.startswith("/private "):
                    continue  # privacy routes never reach the classifier
                for prompt in prompts:
                    start = perf_counter()
                    prob, tokens = score(engine, text, previous, prompt)
                    row = dict(session=session, turn=i, label=int(label), prompt=prompt, score=prob,
                               tokens=tokens, ms=round(1000*(perf_counter()-start), 1))
                    rows.append(row)
                    print(json.dumps(row), file=f, flush=True)
                previous = text
            print(session, len(rows), flush=True)
    return rows


def report(rows, threshold, prompts=PRIMARY):
    for prompt in prompts:
        times = sorted(r["ms"] for r in rows if r["prompt"] == prompt)
        for t in sorted({.5, threshold}):
            m = metrics(rows, prompt, t)
            fp, fn = m["fp"], m["fn"]
            print(m, f'FPR {fp/(fp+m["tn"]):.1%} FNR {fn/(fn+m["tp"]):.1%}',
                  "median ms", statistics.median(times), "p95", times[int(.95*(len(times)-1))])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("out", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dev-only", action="store_true")
    mode.add_argument("--locked", action="store_true", help="Use an existing selection for holdout only.")
    mode.add_argument("--statement", action="store_true", help="Separate exploratory declarative prompt.")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    selection = args.out / "selection.json"
    start = perf_counter()
    with closing(open_engine(args.model)) as engine:
        print("load seconds", perf_counter()-start, flush=True)
        dev = {s: [(i in TARGETS.get(s, {}), t) for i, t in enumerate(ts)] for s, ts in SESSIONS.items()}
        if args.statement:
            from gate_cases import HOLDOUT
            for name, cases in (("dev", dev), ("holdout", HOLDOUT)):
                rows = evaluate(engine, cases, args.out / f"{name}-statement.jsonl", ["statement"])
                report(rows, .05, ["statement"])
        elif not args.locked:
            rows = evaluate(engine, dev, args.out / "dev.jsonl")
            selected = choose(rows)
            selection.write_text(json.dumps(selected, indent=2), encoding="utf-8")
            print("locked", selected)
            report(rows, selected["threshold"])
        if not args.dev_only and not args.statement:
            from gate_cases import HOLDOUT
            locked = json.loads(selection.read_text(encoding="utf-8"))
            report(evaluate(engine, HOLDOUT, args.out / "holdout.jsonl"), locked["threshold"])
