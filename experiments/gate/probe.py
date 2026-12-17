"""Replay just the first 12 turns' writes, then issue fixed fresh-context retrieval probes."""
import argparse
import asyncio
import json
import logging
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from mcp.shared.memory import create_connected_server_and_client_session

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from memory_chat import memory_call
from memory_db import MemoryStore
from memory_server import build_server

# Each expected phrase must occur in a current title or body in the top three.
CASES = [
    [("What is the name of my magazine?", ["magazine", "arrowroot"]),
     ("Where do I print Arrowroot?", ["kite house"]),
     ("What did I name my kitten?", ["miso"]),
     ("Who signs off on the final proof?", ["nisha rao"]),
     ("Where is the magazine archive?", ["locker 14"])],
    [("Where did I get a job?", ["gull rock", "outreach coordinator"]),
     ("What is my official job title?", ["outreach coordinator"]),
     ("What's the name of my partner's record shop?", ["static bloom"]),
     ("When do we run public star nights?", ["second saturday"]),
     ("Where does the telescope case go?", ["cupboard c"])],
]


async def run(folder, arm):
    events = [json.loads(line) for line in (folder/arm/"events.jsonl").read_text(encoding="utf8").splitlines()]
    events = [e for e in events if e["turn"] < 12]
    assert [e["turn"] for e in events if "answer" in e] == list(range(12))
    with TemporaryDirectory() as temp:
        store = MemoryStore(Path(temp)/"probe.sqlite3")
        async with create_connected_server_and_client_session(build_server(store, universal=True)) as session:
            for event in events:
                for (tool, args), original in zip(event.get("calls", []), event.get("results", []), strict=True):
                    if tool == "remember":
                        actual = await memory_call(session, tool, args)
                        for key in ("status", "memory_id", "revision_id"):
                            if actual.get(key) != original.get(key):
                                raise ValueError((arm, key, original, actual))
        # New client, no agent history or hints.
        results = []
        async with create_connected_server_and_client_session(build_server(store, universal=True)) as session:
            for query, expected in CASES[int(arm in "defh")]:
                found = await memory_call(session, "recall", {"query": query})
                ranking = []
                for hit in found.get("matches", [])[:3]:
                    record = await memory_call(session, "read", {"memory_id": hit["memory_id"]})
                    text = (record["title"] + " " + record["body"]).casefold()
                    ranking.append(dict(id=record["memory_id"], text=text))
                rank = next((i for i, r in enumerate(ranking, 1) if all(x in r["text"] for x in expected)), None)
                results.append(dict(query=query, expected=expected, rank=rank, ranking=ranking))
    return results


async def main(folder):
    output = {}
    for arm in "abcdefgh":
        output[arm] = await run(folder, arm)
        print(arm, [r["rank"] for r in output[arm]], flush=True)
    (folder/"retrieval.json").write_text(json.dumps(output, indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    logging.disable(logging.INFO)
    asyncio.run(main(parser.parse_args().folder))
