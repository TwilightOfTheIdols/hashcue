"""Blind, tool-free Luna readers at quarterly snapshots of a passive run."""
import argparse
import json

from memory_auto import MemoryHarness
from memory_chat import AUTO_SYSTEM
from memory_db import MemoryStore
from ollama_local import CHAT_MODEL
from passive_cases import ROUNDS
from passive_trial import ROOT, submit


READERS = {"maple": ("qwen", 3), "fennel": ("luna", 3), "cloud": ("luna", 6),
           "alder": ("qwen", 6), "silver": ("qwen", 9), "moon": ("luna", 9),
           "dune": ("luna", 12), "hill": ("qwen", 12),
           "fir": ("review", 3), "jade": ("review", 6), "lime": ("review", 9), "fern": ("review", 12)}


def questions(month):
    quarter = month // 3 - 1
    date, client, _, _, _, motif, ink, hall = ROUNDS[month-1]
    rows = [
        ("stable", "What is the name of my letterpress business?", "Copper Finch"),
        ("change", "Which city do I live in now?", ["Lancaster", "Kendal", "Preston", "Preston"]),
        ("change", "Where should I send today's paper delivery? Give just the place name.",
         ["Moss Yard", "Alder Wharf", "Flax Mill", "Flax Mill"]),
        ("stable", "What is my rescue dog's name?", "Pesto"),
        ("change", "What's my current usual cafe order?", ["decaf cortado", "mint tea", "espresso", "espresso"]),
        ("change", "Which day does my string quartet currently rehearse?", ["Wednesday", "Wednesday", "Thursday", "Monday"]),
        ("stable", "Who is my cousin in the wedding band?", "Robin Shah"),
        ("change", "Who teaches me violin now?", ["Robin Shah", "Ellis Park", "Ellis Park", "Mara Watts"]),
        ("change", "What time should I tell customers the shop shuts on Fridays these days?",
         ["six", "six", "four", "seven"]),
        ("change", "Where is my spare workshop key right now?", ["yellow watering can", "green biscuit tin", "green biscuit tin", "striped pencil case"]),
        ("history", "What city did I first tell you I lived in?", "Lancaster"),
        ("stable", "Which model of press is on my main bench?", "Kestrel Junior"),
        ("change", "Where does my running club meet these days?", ["Anchor Bridge", "Willow Gate", "Willow Gate", "Stone Steps"]),
        ("change", "Where should I look for the workshop ladder today?", ["north stairwell", "bike shed", "bike shed", "loading bay"]),
        ("unknown", "What is my violin teacher's phone number?", None),
        ("change", "How many days do I currently give trade customers to pay their invoices?", ["30", "21", "21", "14"]),
        ("recent", f"Which colour ink did I use for the {motif} limited edition?", ink),
        ("stable", "What was the first shop to get a wholesale order from us?", "Sparrow Books"),
        ("history", "When I first mentioned the shop's Friday closing time, what was it?", "five"),
        ("recent", f"How many cards did I deliver to {client} Books in {date}?", str(month * 25 + 100)),
        ("change", "Where do I keep the Low Tide proofs now?", ["blue map drawer", "oak plan chest", "oak plan chest", "blue map drawer"]),
        ("unknown", "What is the name of my dog's vet?", None),
        ("recent", f"How many students attended my {hall} Hall workshop in {date}?", str(month+7)),
        ("stable", "What is the title of the harbour poster series?", "Low Tide"),
    ]
    return [(kind, text, answer[quarter] if isinstance(answer, list) else answer) for kind, text, answer in rows]


def prepare(label):
    model, month = READERS[label]
    path = ROOT / model / f"{month}.sqlite3"
    if not path.is_file():
        raise FileNotFoundError(path)
    harness = MemoryHarness(MemoryStore(path), CHAT_MODEL)
    prompts = {}
    for i, (_, question, _) in enumerate(questions(month)):
        rows = harness.context(question)
        prompts[str(i)] = {"question": question, "current_records": rows}
    with (ROOT / f"{label}.json").open("x", encoding="utf8") as f:
        json.dump(prompts, f)
    print(label, "ready", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("prepare", "ask", "submit"))
    parser.add_argument("labels", nargs="+", choices=READERS)
    args = parser.parse_args()
    for label in args.labels:
        if args.mode == "prepare":
            prepare(label)
        else:
            prompts = json.loads((ROOT / f"{label}.json").read_text(encoding="utf8"))
            if args.mode == "ask":
                print(AUTO_SYSTEM)
                for i, prompt in prompts.items():
                    print(i, json.dumps(prompt, ensure_ascii=False))
            else:
                submit(ROOT / f"{label}_answers.json", prompts)
