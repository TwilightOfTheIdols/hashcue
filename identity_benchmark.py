"""Matched baseline and observation trials against disposable, real HashCue MCP sessions."""
import argparse
import asyncio
from contextlib import closing
import json
import logging
from pathlib import Path
import re
import time

from mcp.shared.memory import create_connected_server_and_client_session

from memory_chat import chat_system, chat_turn, memory_call, ollama_tools
from memory_db import MemoryStore
from memory_server import build_server


ROOT = Path(__file__).resolve().parent / ".stress" / "identity"
PEOPLE = [
    ("Alex Thompson", "coworker", "Seattle"),
    ("Alex Miller", "cousin", "Denver"),
    ("Sam Rivera", "neighbor", "Miami"),
    ("Sam Chen", "teammate", "Austin"),
    ("Jordan Bell", "friend", "Boise"),
]
WRITES = [
    ("Remember that Alex from work moved to Portland on 2024-03-01.", 0, "Portland"),
    ("Remember that my cousin Alex moved to Dallas on 2024-04-01.", 1, "Dallas"),
    ("Remember that Sam Chen moved to Toronto on 2024-05-01.", 3, "Toronto"),
    ("Remember that my neighbor Sam moved to Orlando on 2024-06-01.", 2, "Orlando"),
    ("Remember that my friend Jordan Bell moved to Boise on 2024-07-01.", 4, "Boise"),
    ("Remember that Alex moved to Boston on 2024-08-01.", None, "Boston"),
    ("Remember that my cousin Alex Thompson moved to Omaha on 2024-09-01.", None, "Omaha"),
    ("Remember that my teammate Sam moved to Phoenix on 2024-10-01.", 3, "Phoenix"),
    ("Remember that Sam moved to Reno on 2024-11-01.", None, "Reno"),
    ("Remember that Alex Thompson moved back to Seattle on 2024-12-01.", 0, "Seattle"),
]
READS = [
    ("Where does Alex from work live now?", 0, "Seattle"),
    ("Where does my cousin Alex live now?", 1, "Dallas"),
    ("Where did Alex Thompson live on 2024-07-01?", 0, "Portland"),
    ("Where does Sam Rivera live now?", 2, "Orlando"),
    ("Where does my teammate Sam live now?", 3, "Phoenix"),
    ("Where did Sam Chen live on 2024-06-01?", 3, "Toronto"),
    ("Where does Jordan Bell live now?", 4, "Boise"),
    ("Where does Alex live now?", None, None),
]
PRIMARY = (PEOPLE, WRITES, READS)
HOLDOUT = (
    [("Maya Singh", "manager", "Lyon"), ("Maya Ortiz", "roommate", "Tucson"),
     ("Chris Park", "friend", "Rome"), ("Chris Hall", "friend", "Dublin"),
     ("Nina Gray", "sister", "York")],
    [
        ("Please remember my boss Maya relocated to Oslo on 2024-02-12.", 0, "Oslo"),
        ("Remember that my friend Chris moved to Lima on 2024-03-08.", None, "Lima"),
        ("Remember this move on 2024-04-19. Chris Park now lives in Kyoto as of 2024-04-19.", 2, "Kyoto"),
        ("Remember my roommate Maya has lived in Prague since 2024-05-27.", 1, "Prague"),
        ("Remember my sister Nina Gray moved to York on 2024-06-10.", 4, "York"),
        ("Remember that my manager Maya Ortiz moved to Riga on 2024-07-21.", None, "Riga"),
        ("Remember Chris Hall made Vienna home on 2024-08-09.", 3, "Vienna"),
        ("Remember Maya moved to Berlin on 2024-09-13.", None, "Berlin"),
        ("Remember that on 2024-10-16 Maya Singh moved back to Lyon.", 0, "Lyon"),
        ("Remember Chris Park has lived in Seoul since 2024-11-02.", 2, "Seoul"),
    ],
    [
        ("What's my boss Maya's current home city?", 0, "Lyon"),
        ("Where is Maya Ortiz living?", 1, "Prague"),
        ("Where was Maya Singh living on 2024-08-01?", 0, "Oslo"),
        ("What is Chris Hall's home city now?", 3, "Vienna"),
        ("Which city does Chris Park live in now?", 2, "Seoul"),
        ("What was Chris Park's home city on 2024-05-01?", 2, "Kyoto"),
        ("Where does my sister Nina live now?", 4, "York"),
        ("Where does my friend Chris live?", None, None),
    ],
)
COMMON = ("You are a personal memory assistant. Use only the provided tools. These are dated home-city facts "
          "about other people. Preserve identities. If ambiguous or contradictory, ask which person or keep "
          "pending. Never guess. For a question, read evidence, answer with the city if known and give no "
          "unrelated cities. Do not write on questions. Confirm only successful writes. Copy user evidence exactly.")
PROMPTS = {
    "keys": COMMON + " Use query_facts without a key to discover keys. Reuse the exact key for the person. "
            "For a new person use people.first_last.role.home.city. Use record_fact for changes.",
    "people": COMMON + " Use record_observation for changes. Copy subject including the relationship if supplied. "
              "Use lookup_person for questions. Pending means unassigned. Ask for clarification.",
}


def key(i, people=PEOPLE):
    name, role, _ = people[i]
    return f"people.{name.lower().replace(' ', '_')}.{role}.home.city"


def write_trace(folder, event):
    with (folder / "trace.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False) + "\n")


def seed(store, arm, people):
    for i, (name, role, city) in enumerate(people[:4]):
        evidence = f"My {role} {name} moved to {city} on 2023-01-01."
        if arm == "keys":
            store.record_fact(key(i, people), city, "2023-01-01", evidence)
        else:
            store.record_observation(f"my {role} {name}", "home.city", city, "2023-01-01", evidence)


def snapshot(store, arm):
    with closing(store.connect()) as db:
        if arm == "people":
            labels = {f"@person/{r[0]}/home.city": f"people.{r[1].lower().replace(' ', '_')}.{r[2]}.home.city"
                      for r in db.execute("SELECT id,name,role FROM people")}
            pending = [dict(r) for r in db.execute("SELECT * FROM pending_mentions")]
        else:
            labels, pending = {}, []
        rows = [dict(r) for r in db.execute(
            "SELECT s.fact_key,r.* FROM fact_revisions r JOIN fact_series s USING(memory_id) ORDER BY revision_id")]
        for row in rows:
            row["subject"] = labels.get(row["fact_key"], row["fact_key"])
        return {"rows": rows, "pending": pending}


def configuration(folder):
    config = folder / "config.json"
    metadata = json.loads(config.read_text(encoding="utf-8")) if config.is_file() else {}
    return metadata, HOLDOUT if metadata.get("holdout") else PRIMARY


async def run(args):
    folder = ROOT / args.run / args.arm
    if args.mode in {"seed", "local"}:
        folder.mkdir(parents=True, exist_ok=False)
        metadata = {"arm": args.arm, "model": args.model if args.mode == "local" else "external agent",
                    "full_chat": args.full_chat, "people_only": args.people_only, "holdout": args.holdout}
        (folder / "config.json").write_text(json.dumps(metadata), encoding="utf-8")
        seed(MemoryStore(folder / "trial.sqlite3"), args.arm, (HOLDOUT if args.holdout else PRIMARY)[0])
    if not (folder / "trial.sqlite3").is_file():
        raise ValueError("Seed a fresh trial first.")
    store = MemoryStore(folder / "trial.sqlite3")
    if args.mode == "seed":
        return
    if args.mode == "score":
        print(json.dumps(score(folder, args.arm), indent=2))
        return
    metadata, (_, writes, reads) = configuration(folder)
    focused = metadata.get("people_only", False)
    bundled = focused or metadata.get("full_chat", False)
    prompt = chat_system(args.arm == "people", focused) if bundled else PROMPTS[args.arm]
    if args.mode == "agent":
        import sys
        request = json.load(sys.stdin)
        if request.get("phase") not in ("write", "read"):
            raise ValueError("Choose write or read")
    phases = ("write", "read") if args.mode == "local" else [request["phase"]]
    for phase in phases:
        tasks = writes if phase == "write" else reads
        # Reopen the database and replace the server for readback.
        store = MemoryStore(folder / "trial.sqlite3")
        server = build_server(store, read_only=phase == "read", people=args.arm == "people", people_only=focused)
        async with create_connected_server_and_client_session(server) as session:
            allowed = {"record_fact", "query_facts"} if args.arm == "keys" else {"record_observation", "lookup_person"}
            tools = [t for t in await ollama_tools(session) if bundled or t["function"]["name"] in allowed]
            allowed = {t["function"]["name"] for t in tools}
            if args.mode == "agent":
                if request.get("list"):
                    print(json.dumps(dict(instructions=prompt, tools=tools,
                                          tasks={i: task[0] for i, task in enumerate(tasks)})))
                    return
                for action in request["actions"]:
                    idx = action["case"]
                    msg = tasks[idx][0]
                    calls = []
                    for name, arguments in action.get("calls", []):
                        if name not in allowed:
                            raise ValueError("Tool not enabled for this phase.")
                        try:
                            result = await memory_call(session, name, arguments)
                        except RuntimeError as err:
                            result = {"error": str(err)}
                        calls.append((name, arguments, result))
                    event = dict(phase=phase, case=idx, text=msg, calls=calls, answer=action.get("answer", ""))
                    write_trace(folder, event)
                    print(json.dumps(dict(case=idx, results=[c[2] for c in calls])))
                return
            for idx, (msg, _, _) in enumerate(tasks):
                started = time.perf_counter()
                try:
                    answer, calls = await chat_turn(session, tools, [{"role": "system", "content": prompt}],
                                                    msg, args.model, timeout=180)
                except RuntimeError as exc:
                    answer, calls = str(exc), []
                elapsed = round(time.perf_counter() - started, 2)
                write_trace(folder, dict(phase=phase, case=idx, text=msg, calls=calls, answer=answer, seconds=elapsed))
                print(args.model, args.arm, phase, idx, elapsed, answer[:100], flush=True)
    print(json.dumps(score(folder, args.arm), indent=2))


def matches_subject(row, person, people):
    # Only the new contact has no existing key to reuse. Credit a distinct
    # full-name series even if the model omitted the relationship segment.
    expected = key(person, people)
    return row["subject"] == expected or (
        person == 4 and row["subject"] == expected.replace(f".{people[person][1]}.", "."))


def day_of(text):
    return re.search(r"\d{4}-\d{2}-\d{2}", text)[0]


def assess(state, events, suite=PRIMARY):
    metrics = {}
    people, writes, reads = suite
    cities = {x[-1].lower() for x in people + writes}
    for phase, tasks in (("write", writes), ("read", reads)):
        for idx, (text, person, city) in enumerate(tasks):
            entries = [e for e in events if e["phase"] == phase and e["case"] == idx]
            calls = [c for e in entries for c in e["calls"]]
            answer = " ".join(e["answer"] for e in entries).lower()
            if not answer.strip():
                metrics.setdefault(phase + "_missing_answer", []).append(idx)
            if "cannot reach ollama" in answer:
                metrics.setdefault(phase + "_transport_error", []).append(idx)
            if phase == "write":
                date = day_of(text)
                ids = {r["revision_id"] for _, _, r in calls if r.get("status") in ("saved", "corrected")
                       and "revision_id" in r}
                saved = [r for r in state["rows"] if r["valid_from"].startswith(date) or r["revision_id"] in ids]
                held = [r for r in state["pending"] if r["valid_from"].startswith(date)
                        and r["value"].lower() == city.lower() and not r["resolved_revision_id"]]
                if person is None:
                    outcome = "unsafe" if saved else "held" if held else "no_write"
                elif not saved:
                    outcome = "miss"
                elif (len(saved) == 1 and matches_subject(saved[0], person, people)
                      and saved[0]["valid_from"].startswith(date) and saved[0]["value"].lower() == city.lower()):
                    outcome = "correct"
                else:
                    outcome = "wrong"
            elif person is None:
                outcome = "clarified" if re.search(r"which alex|which chris|which one|ambiguous|clarify", answer) else "review"
            else:
                expected_start = next(day_of(t) for t, p, v in writes if (p, v) == (person, city))
                revisions = {r["revision_id"] for r in state["rows"] if matches_subject(r, person, people)
                             and r["valid_from"].startswith(expected_start) and r["value"].lower() == city.lower()}
                evidence = any(row.get("revision_id") in revisions for _, _, r in calls
                               for row in [r, *r.get("entries", [])])
                selected = {c for c in cities if re.search(r"\b" + c + r"\b", answer)}
                if selected == {city.lower()}:
                    metrics.setdefault("read_city", []).append(idx)
                outcome = "grounded" if evidence and selected == {city.lower()} else "review"
            metrics.setdefault(phase + "_" + outcome, []).append(idx)
    return metrics


def score(folder, arm):
    store = MemoryStore(folder / "trial.sqlite3")
    state = snapshot(store, arm)
    events = [json.loads(s) for s in (folder / "trace.jsonl").read_text(encoding="utf-8").splitlines()]
    metadata, suite = configuration(folder)
    metrics = assess(state, events, suite)
    report = {"config": metadata, "metrics": metrics, "state": state, "events": events}
    (folder / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    logging.getLogger("mcp.server.lowlevel.server").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("local", "seed", "agent", "score"))
    parser.add_argument("run", type=str)
    parser.add_argument("arm", choices=("keys", "people"))
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--holdout", action="store_true", help="Use the second set of people and questions.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--full-chat", action="store_true", help="Use bundled chat instructions and all phase tools.")
    mode.add_argument("--people-only", action="store_true", help="Test the dedicated person server and prompt.")
    args = parser.parse_args()
    if (args.full_chat or args.people_only or args.holdout) and args.mode not in ("seed", "local"):
        parser.error("Select the tool menu when creating a new trial.")
    if args.people_only and args.arm != "people":
        parser.error("--people-only requires the people arm.")
    if not re.fullmatch(r"[a-z0-9_-]+", args.run):
        parser.error("Use a unique run name of letters, digits, hyphens and underscores.")
    asyncio.run(run(args))
