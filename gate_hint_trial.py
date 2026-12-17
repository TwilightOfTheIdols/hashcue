"""Exploratory comparison. Force the flag on, isolate each message, vary only the hint."""
import argparse
import asyncio
from contextlib import closing
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session
from memory_chat import gated_turn, ollama_tools
from memory_db import MemoryStore
from memory_gate import HINT
from memory_server import build_server
from memory_universal import GUIDE
from ollama_local import CHAT_MODEL

DIRECT = ("First decide whether the user just shared a lasting personal fact. "
          "If yes, your first action must be to call remember with that fact. "
          "Skip quotations, examples, secrets, speculation and temporary requests. "
          "Answer the user's task too. Only search if you need information missing from the chat.")
CASES = [
    (1, "My dog is named Biscuit. Suggest one nickname."),
    (0, "A character says 'My dog is named Biscuit.' Suggest one nickname for the dog."),
    (1, "My CLI project is called Millwheel. Give me a tagline."),
    (0, "What if I named a CLI project Millwheel? Give me a tagline."),
    (1, "I prefer oat milk in coffee. Is it good for foam?"),
    (0, "I'm trying oat milk in my coffee just this once. Is it good for foam?"),
    (1, "I bought a Korg Minilogue XD. Does it have a sequencer?"),
    (0, "If I bought a Korg Minilogue XD would I get a sequencer?"),
]


async def run(out):
    with TemporaryDirectory() as tmp, out.open("w", encoding="utf-8") as f:
        for i, (label, text) in enumerate(CASES):
            for policy, hint in (("original", HINT), ("direct", DIRECT)):
                store = MemoryStore(Path(tmp) / f"{i}-{policy}.sqlite3")
                server = build_server(store, universal=True)
                async with create_connected_server_and_client_session(server) as session:
                    with patch("memory_gate.HINT", hint):
                        answer, calls = await gated_turn(
                            lambda *_: True, session, await ollama_tools(session),
                            [dict(role="system", content=GUIDE)], text, CHAT_MODEL)
                    with closing(store.connect()) as db:
                        records = [list(r) for r in db.execute("SELECT id,title,body,status FROM memories")]
                    print(json.dumps(dict(user=text, label=label, policy=policy, calls=calls,
                                          answer=answer, records=records)), file=f, flush=True)
                    print(i, policy, [n for n, *_ in calls], records, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    logging.disable(logging.INFO)
    asyncio.run(run(parser.parse_args().out))
