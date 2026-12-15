"""A fresh writer takes each phase. No memories or IDs are supplied by the harness."""
import argparse
import asyncio
import logging

from agent_workflow import ROOT, revision_ranking, run
from life_cases import PHASES, READS
from memory_db import MemoryStore


READERS = {"ash": ("errands", False), "pine": ("errands", True),
           "bay": ("studio", True), "sea": ("studio", False)}
RETRY = [PHASES["return"][i] for i in (2, 5, 15)]


def snapshot(source, dest):
    # Only called between phases with the writer stopped.
    with dest.open("xb") as f:
        f.write(source.read_bytes())


if __name__ == "__main__":
    logging.disable(logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seed", "agent", "checkpoint", "index", "readers", "retry"))
    parser.add_argument("label", choices=("brook", "ridge"))
    parser.add_argument("phase", choices=PHASES.keys() | READERS.keys() | {"retry"})
    args = parser.parse_args()
    args.run = "life_" + args.label
    args.interface, args.model = "universal", "gpt-6-luna"
    folder = ROOT / args.run
    path = folder / "trial.sqlite3"
    if args.phase == "retry":
        args.run += "_retry"
        dest = ROOT / args.run
        if args.mode == "retry":
            dest.mkdir()
            snapshot(folder / "handoff.sqlite3", dest / path.name)
            snapshot(folder / "config.json", dest / "config.json")
            MemoryStore(dest / path.name).index_revisions()
        elif args.mode == "agent":
            asyncio.run(run(args, scenarios={"retry": RETRY}, phase_name="retry"))
        else:
            parser.error("Choose retry or agent.")
    elif args.mode == "index":
        if not path.exists():
            parser.error("No writer archive")
        print(MemoryStore(path).index_revisions(), "dated vectors added")
    elif args.mode == "checkpoint":
        snapshot(path, folder / (args.phase + ".sqlite3"))
    elif args.mode == "readers":
        for reader in READERS:
            dest = ROOT / (args.run + "_" + reader)
            dest.mkdir()
            snapshot(folder / "return.sqlite3", dest / path.name)
            snapshot(folder / "config.json", dest / "config.json")
    elif args.mode == "agent" and args.phase in READERS:
        topic, ranked = READERS[args.phase]
        args.run += "_" + args.phase
        tasks = {"read": [question for question, answer in READS[topic]]}
        with revision_ranking(ranked):
            asyncio.run(run(args, scenarios=tasks, phase_name="read"))
    else:
        with revision_ranking(args.phase == "return"):
            asyncio.run(run(args, scenarios=PHASES, phase_name=args.phase))
