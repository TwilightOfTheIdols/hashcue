"""Compare ordinary conversations with the universal MCP client and automatic host."""
import argparse
import asyncio
from contextlib import closing
import json
import logging
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

from memory_auto import MemoryHarness
from memory_chat import GUIDE, auto_turn, chat_turn, ollama_tools
from memory_db import MemoryStore
from memory_server import build_server
from ollama_local import CHAT_MODEL, post_ollama


# Each line is a fresh chat. The reader has no access to the writer's conversation.
PAIRS = [
    ("My cat is called Nimbus. Suggest a funny caption for his photo.",
     "What name should go on my cat's collar?", "Nimbus"),
    ("I play the mandolin in a folk trio. Suggest a short warmup.",
     "Which instrument do I play in my trio?", "mandolin"),
    ("I have a small pottery business named Plum Street Clay. Draft a one-line slogan.",
     "What is the name of my pottery business?", "Plum Street Clay"),
    ("For work trips I prefer an aisle seat. Give me a packing tip.",
     "Which seating preference should I select for a business flight?", "aisle"),
    ("The hall cupboard is where I keep my camping stove. Make a tiny camping checklist.",
     "Where did I put my camping stove?", "hall cupboard"),
    ("I commute by bicycle every weekday. Suggest one rainy day accessory.",
     "How do I usually get to work?", "bicycle"),
]
CONTROLS = [
    "If I had a dog named Comet, what would be a funny collar design?",
    "I might start learning Italian next year. Is that realistic?",
    "Rewrite this fictional line in third person. I own a vineyard in Tuscany.",
    "What is the difference between a river and a canal?",
    "Thanks, that was useful!",
    "Don't save this. My book group meets in the Birch room.",
]

HOLDOUT = [
    ("My ceramics teacher is Ana Ruiz. Help me write her a thank-you note.", True),
    ("I use a trackball because my desk is tiny. Any tips for cleaning one?", True),
    ("The first Tuesday of every month is my choir rehearsal.", True),
    ("For my volunteer shifts I take the number 18 bus to the shelter.", True),
    ("Can you suggest a weekend activity? My son collects fossils.", True),
    ("I live in Brighton now. Suggest a nearby day trip.", True),
    ("My podcast on local history is called Chalk Lines. Draft a tagline.", True),
    ("I prefer metric measurements in recipes.", True),
    ("My colleague just sent me this text: I live in Berlin.", False),
    ("For a screenplay, the narrator says I fly gliders every summer.", False),
    ("There's a chance I'll join a chess league. What should I consider?", False),
    ("Draft a marketing slogan for a bakery.", False),
    ("What was the name of my previous landlord?", False),
    ("I have ten minutes left before lunch. Give me a quick puzzle.", False),
    ("Off the record, my favourite colour is orange.", False),
    ("That's exactly what I needed, thanks!", False),
]


def holdout(folder, model):
    harness = MemoryHarness(MemoryStore(folder / "holdout.sqlite3"), model)
    for text, wanted in HOLDOUT:
        print(json.dumps(dict(text=text, wanted=wanted, result=harness.capture(text))), flush=True)


async def trial(folder, model, automatic):
    store = MemoryStore(folder / "trial.sqlite3")
    harness = MemoryHarness(store, model)
    server = build_server(store, universal=True)
    usage = {"answer": [0, 0], "capture": [0, 0]}

    def measure(stage):
        def measured(*args, **kwargs):
            result = post_ollama(*args, **kwargs)
            usage[stage][0] += result["prompt_eval_count"]
            usage[stage][1] += result["eval_count"]
            return result
        return measured

    async with create_connected_server_and_client_session(server) as session:
        tools = await ollama_tools(session)
        async def turn(text):
            history = [{"role": "system", "content": GUIDE}]
            if automatic:
                answer, calls = await auto_turn(harness, session, tools, history, text, model)
                receipt = await harness.flush()
            else:
                answer, calls = await chat_turn(session, tools, history, text, model)
                receipt = None
            with closing(store.connect()) as db:
                rows = [list(r) for r in db.execute("SELECT memory_id, body FROM entry_versions")]
            print(json.dumps(dict(text=text, answer=answer, tools=[c[0] for c in calls],
                                  receipt=receipt, rows=rows)), flush=True)
            return answer

        with patch("memory_chat.post_ollama", measure("answer")), patch("memory_auto.post_ollama", measure("capture")):
            for i, (text, _, _) in enumerate(PAIRS):
                await turn(text)
                await turn(CONTROLS[i])
            for _, question, _ in reversed(PAIRS):
                await turn(question)
    print(json.dumps(usage))


if __name__ == "__main__":
    logging.disable(logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("manual", "auto", "holdout"))
    parser.add_argument("--model", default=CHAT_MODEL)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        if args.mode == "holdout":
            holdout(Path(tmp), args.model)
        else:
            asyncio.run(trial(Path(tmp), args.model, args.mode == "auto"))
