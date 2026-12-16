"""Compact, auditable bridge from external agents to the universal MCP server."""
import asyncio
import json
import logging
import re
import shutil
import sys
from pathlib import Path

from mcp.shared.memory import create_connected_server_and_client_session

from memory_chat import memory_call
from memory_db import MemoryStore
from memory_server import build_server
from passive_trial import DATA, POINTS

ROOT = Path(__file__).resolve().parent / ".stress" / "policy_year"
ARMS = ("oak", "elm", "ash")
POLICY = {
    "oak": "You are a personal assistant. Answer each user turn briefly. Persistent memory is optional.",
    "elm": "You are a personal assistant. Answer each user turn briefly. Decide explicitly on memory use for every turn.",
    "ash": "You are the dedicated memory manager for a personal assistant. Decide what to keep from each turn. No user replies.",
}
SIZES = (1, 3, 2, 4, 1, 3, 2, 4)


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def messages(month):
    labels, turns = {}, []
    i = 20*(month-1)
    for size in SIZES:
        text = []
        for j in range(i, i+size):
            for n, s in enumerate(re.split(r"(?<=[.!?])\s+", DATA[j][2])):
                key = f"{j}{chr(97+n)}"
                labels[key] = s
                text.append(f"[{key}] {s}")
        turns.append(" ".join(text))
        i += size
    return labels, turns


def instructions(arm):
    return POLICY[arm] + """
Treat bracketed sentence IDs as metadata. Respect privacy and opt-outs. Keep useful lasting user facts
and distinct events when appropriate. Ignore fiction, guesses and transient chatter. No need to tell
the user about the memory system. Return one JSON object per batch. All keys except finish are optional.
"save" is a list of chosen sentence IDs from the user turns. "find" is a list of semantic search strings.
Use any number, including none. Results give possible matches [memory ID, current text]. For blocked
quotes use "resolve" mapping each blocked sentence ID to "new" for a distinct record, an integer
candidate ID for replacement, or "skip" for no write. Recheck any fresh matches. Keep separate events separate.
End the month after any resolutions with {"finish":true}.""" + (
        ' Include "answers" with eight strings, one short reply per turn, in the finish object.'
        if arm != "ash" else "") + (
        ' Include "decisions" with eight strings like "save", "find", "both" or "none" in the finish object.'
        if arm == "elm" else "")


def log(folder, obj):
    with (folder / "log.jsonl").open("a", encoding="utf8") as f:
        print(compact(obj), file=f)


def load(folder, month):
    path = folder / "log.jsonl"
    if not path.exists():
        return []
    return [e for e in map(json.loads, path.read_text(encoding="utf8").splitlines()) if e["month"] == month]


async def writer(folder, arm, month, action):
    folder.mkdir(parents=True, exist_ok=True)
    if month > 1 and not (folder / f"done{month}").exists():
        raise ValueError("Previous month unfinished")
    if (folder / f"done{month+1}").exists():
        raise ValueError("Month finished")
    labels, turns = messages(month)
    if action is None:
        if month % 3 == 1:
            print(instructions(arm))
        for n, turn in enumerate(turns, 1):
            print(n, turn)
        return
    events = load(folder, month)
    prior = {k: v for e in events for k, v in e["results"].items()}
    save, resolve = action.get("save", []), action.get("resolve", {})
    if len(set(save)) != len(save) or not set(save) <= labels.keys() - prior.keys():
        raise ValueError("Only propose fresh sentence IDs once")
    if not set(resolve) <= {k for k, v in prior.items() if v["status"] == "needs_review"}:
        raise ValueError("Use a currently blocked ID")
    if action.keys() - {"answers", "decisions", "finish", "save", "resolve", "find"}:
        raise ValueError("Unexpected keys")
    finish = action.get("finish", False)
    if finish and arm != "ash":
        answers = action.get("answers", [])
        if len(answers) != len(turns) or not all(isinstance(a, str) and a for a in answers):
            raise ValueError("Return eight replies")
    if finish and arm == "elm":
        decisions = action.get("decisions", [])
        if len(decisions) != len(turns) or not set(decisions) <= {"save", "none", "find", "both"}:
            raise ValueError("Return eight decisions")
    for k, decision in resolve.items():
        if decision in ("skip", "new"):
            continue
        if type(decision) is not int or decision not in [c["memory_id"] for c in prior[k]["candidates"]]:
            raise ValueError(f"Choose a suggested ID for {k}")
    path = folder / "live.sqlite3"
    server = build_server(MemoryStore(path), universal=True)
    results, output, calls = {}, {}, []
    async with create_connected_server_and_client_session(server) as session:
        async def tool(name, args):
            try:
                result = await memory_call(session, name, args)
            except RuntimeError as exc:
                result = dict(status="error", message=str(exc))
            calls.append([name, args, result])
            return result

        for query in action.get("find", []):
            output[query] = (await tool("recall", {"query": query})).get("matches", [])[:3]
        for k, decision in [*resolve.items(), *((key, None) for key in save)]:
            args = dict(title=labels[k][:80], content=labels[k])
            if decision == "skip":
                results[k] = {"status": "skip"}
                continue
            if decision == "new":
                args["separate_token"] = prior[k].get("separate_token")
            elif decision is not None:
                candidates = {c["memory_id"]: c["revision_id"] for c in prior[k]["candidates"]}
                args.update(edit_id=decision, expected_revision_id=candidates[decision])
            r = results[k] = await tool("remember", args)
            if r["status"] == "needs_review":
                output[k] = [[c["memory_id"], c["excerpt"]] for c in r.get("candidates", [])]
            elif r["status"] == "error":
                output[k] = r["message"]
    unresolved = [k for k, r in (prior | results).items() if r["status"] == "needs_review"]
    if unresolved:
        output["blocked"] = unresolved
    done = bool(finish and not unresolved)
    output["state"] = "done" if done else "open"
    log(folder, dict(month=month, action=action, results=results, calls=calls, output=output))
    if done:
        if month in POINTS:
            shutil.copyfile(path, folder / f"{month}.sqlite3")
        (folder / f"done{month+1}").touch(exist_ok=False)
    print(compact(output))


if __name__ == "__main__":
    logging.disable(logging.INFO)
    mode, arm, raw = sys.argv[1:]
    month = int(raw)
    if arm not in ARMS or mode not in ("show", "send") or month not in range(1, 13):
        raise ValueError("Use show/send oak/elm/ash 1..12")
    asyncio.run(writer(ROOT / arm, arm, month, None if mode == "show" else json.load(sys.stdin)))
