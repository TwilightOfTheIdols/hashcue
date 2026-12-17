"""Compare manual tools, per-turn flags, and the identical hint on every turn."""
import argparse
import asyncio
from contextlib import closing
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

import memory_chat
from gate_cases import PAIRED
from memory_db import MemoryStore
from memory_gate import open_engine, score
from memory_server import build_server
from memory_universal import GUIDE
from ollama_local import CHAT_MODEL, post_ollama


async def run(args):
    selected = json.loads((args.out / "selection.json").read_text(encoding="utf-8"))
    with closing(open_engine(args.model)) as engine, TemporaryDirectory() as tmp, (
            args.out / "chat.jsonl").open("w", encoding="utf-8") as f:
        for name, turns in PAIRED.items():
            for policy in ("manual", "gate", "always"):
                store = MemoryStore(Path(tmp) / f"{name}-{policy}.sqlite3")
                server = build_server(store, universal=True)
                history = [{"role": "system", "content": GUIDE}]
                async with create_connected_server_and_client_session(server) as session:
                    tools = await memory_chat.ollama_tools(session)
                    for i, (label, text) in enumerate(turns):
                        row = dict(session=name, turn=i, policy=policy, label=label, model=CHAT_MODEL,
                                   hint=False, prompt_tokens=0, generated=0, rounds=0)

                        def flag(text, previous):
                            if policy == "gate":
                                start = perf_counter()
                                prob, _ = score(engine, text, previous, selected["prompt"])
                                row.update(score=prob, gate_ms=round(1000*(perf_counter()-start), 1),
                                           hint=prob >= selected["threshold"])
                            else:
                                row.update(hint=policy == "always")
                            return row["hint"]

                        def measure(*args, **kwargs):
                            result = post_ollama(*args, **kwargs)
                            row["prompt_tokens"] += result["prompt_eval_count"]
                            row["generated"] += result["eval_count"]
                            row["rounds"] += 1
                            return result

                        with patch.object(memory_chat, "post_ollama", measure):
                            answer, calls = await memory_chat.gated_turn(
                                flag, session, tools, history, text, CHAT_MODEL)
                        with closing(store.connect()) as db:
                            records = [list(r) for r in db.execute(
                                "SELECT id,title,body,status FROM memories ORDER BY id")]
                        row.update(calls=calls, answer=answer, records=records)
                        print(json.dumps(row), file=f, flush=True)
                        print(name, i, policy, row["hint"], [n for n, _, _ in calls], len(records), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("out", type=Path)
    logging.disable(logging.INFO)
    asyncio.run(run(parser.parse_args()))
