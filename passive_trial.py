"""Replay a year through the unmodified automatic capture and recall hooks."""
import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
from shutil import copyfile
import sqlite3
import sys
from time import perf_counter
from unittest.mock import patch

from memory_auto import MemoryHarness
from memory_db import MemoryStore
from ollama_local import CHAT_MODEL, post_ollama
from passive_cases import turns


ROOT = Path(__file__).resolve().parent / ".stress" / "passive"
DATA = list(turns())
POINTS = (3, 6, 9, 12)


def inputs(quarter):
    """Use the same filters as capture to build the exact external selector prompts."""
    prompts = {}
    def collect(route, payload):
        prompts[str(i)] = payload["messages"][1]["content"]
        return {"message": {"content": '{"index":0}'}}
    with patch("memory_auto.post_ollama", collect):
        for i, (month, _, text, _) in enumerate(DATA):
            if (month-1)//3 == quarter-1:
                MemoryHarness(None, CHAT_MODEL).capture(text)
    return prompts


def submit(path, expected):
    answers = json.load(sys.stdin)
    if not isinstance(answers, dict):
        raise ValueError("Expected a JSON object keyed by row ID")
    if set(answers) != set(expected):
        raise ValueError(("missing or extra keys", set(expected) ^ set(answers)))
    if path.name.startswith("selector"):
        if any(type(v) is not int or not 0 <= v <= len(expected[k].splitlines()) for k, v in answers.items()):
            raise ValueError("Expected one valid index per turn")
    elif any(not isinstance(v, str) or not v.strip() for v in answers.values()):
        raise ValueError("Expected a short answer per question")
    with path.open("x", encoding="utf8") as f:
        json.dump(answers, f, ensure_ascii=False)
    print(len(answers), "submitted")


async def build(model):
    folder = ROOT / model
    folder.mkdir(parents=True)
    choices = {}
    if model == "luna":
        for quarter in range(1, 5):
            choices.update(json.loads((ROOT / f"selector{quarter}.json").read_text(encoding="utf8")))
    def select(route, payload):
        if model == "luna":
            return {"message": {"content": json.dumps({"index": choices[str(i)]})}}
        return post_ollama(route, payload)
    with patch("memory_auto.post_ollama", select), (folder / "events.jsonl").open("x", encoding="utf8") as log:
        path = folder / "live.sqlite3"
        for i, (month, topic, text, wanted) in enumerate(DATA):
            if i == 0 or DATA[i-1][0] != month:
                harness = MemoryHarness(MemoryStore(path), CHAT_MODEL)
            start = perf_counter()
            context = await asyncio.to_thread(harness.context, text)
            split = perf_counter()
            harness.start(text)
            result = await harness.flush()
            end = perf_counter()
            print(json.dumps(dict(turn=i, month=month, topic=topic, text=text, wanted=wanted,
                                  result=result, hits=[r["memory_id"] for r in context],
                                  lookup=split-start, capture=end-split)), file=log, flush=True)
            if i == len(DATA)-1 or DATA[i+1][0] != month:
                with closing(harness.store.connect()) as db:
                    count = db.execute("SELECT count(*) FROM memories").fetchone()[0]
                print(model, month, count, flush=True)
                if month in POINTS:
                    copyfile(path, folder / f"{month}.sqlite3")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("select", "submit", "build"))
    parser.add_argument("label")
    args = parser.parse_args()
    ROOT.mkdir(parents=True, exist_ok=True)
    if args.mode == "build":
        if args.label not in ("qwen", "luna"):
            parser.error("Use qwen or luna")
        asyncio.run(build(args.label))
    else:
        quarter = int(args.label)
        assert quarter in range(1, 5)
        prompts = inputs(quarter)
        if args.mode == "select":
            from memory_auto import EXTRACT
            print(EXTRACT)
            for i, prompt in prompts.items():
                print(i, prompt.replace("\n", "  "))
        else:
            submit(ROOT / f"selector{quarter}.json", prompts)
