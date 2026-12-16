"""Blind quarterly probes. Model-generated queries, with one or two MCP reads per search."""
import asyncio
import json
import logging
import sys

from mcp.shared.memory import create_connected_server_and_client_session
from memory_chat import memory_call
from memory_db import MemoryStore
from memory_server import build_server
from passive_read import questions
from policy_trial import ARMS, POINTS, ROOT, compact


GUIDE = {
    "oak": "You are the personal assistant. Memory lookup is optional.",
    "elm": "You are the personal assistant. Explicitly decide whether to look up each question.",
    "ash": "You are the dedicated memory manager. Retrieve evidence for the assistant.",
}
QUERY = """ Each question is an independent fresh chat. Return a JSON array in question order,
one short search query per question, or null to skip. Prefix a query with * for full revision history.
Each query opens up to two relevant records. Use only the supplied data."""
ANSWER = """Answer each fresh question independently with only that row's evidence.
Each record lists versions from oldest to current. Give a short exact answer or unknown if
ambiguous or unsupported. Return a JSON array of strings in order."""


def write(path, data):
    with path.open("x", encoding="utf8") as f:
        print(compact(data), file=f)


async def search(db, queries):
    server = build_server(MemoryStore(db), universal=True, read_only=True)
    calls, evidence = [], []
    async with create_connected_server_and_client_session(server) as session:
        async def call(name, args):
            result = await memory_call(session, name, args)
            calls.append([name, args, result])
            return result
        for q in queries:
            rows = []
            if q:
                hits = await call("recall", {"query": q.lstrip("*")})
                for hit in hits["matches"][:2]:
                    record = await call("read", dict(memory_id=hit["memory_id"], history=q.startswith("*")))
                    if "body" in record:
                        rows.append([v["body"] for v in record.get("history", [record])])
            evidence.append(rows)
    return dict(queries=queries, evidence=evidence, calls=calls)


def run(mode, arm, month):
    folder = ROOT / arm
    db = folder / f"{month}.sqlite3"
    trace = folder / f"queries{month}.json"
    questions_only = [q for _, q, _ in questions(month)]
    if arm not in ARMS or month not in POINTS or not db.is_file():
        raise ValueError("Invalid snapshot")
    if mode == "auto":
        rows = automatic_rows(folder, month)
        print(ANSWER, compact(list(zip(questions_only, rows, strict=True))), sep="\n")
        return
    if mode == "show":
        print(GUIDE[arm]+QUERY, compact(questions_only), sep="\n")
        return
    if mode == "evidence":
        rows = json.loads(trace.read_text(encoding="utf8"))["evidence"]
        print(ANSWER, compact(list(zip(questions_only, rows, strict=True))), sep="\n")
        return
    data = json.load(sys.stdin)
    if not isinstance(data, list) or len(data) != len(questions_only):
        raise ValueError("Expected 24 items")
    if mode == "search" and not trace.exists():
        if not all(q is None or isinstance(q, str) and q.strip("* ") for q in data):
            raise ValueError("Expected a query string or null per question")
        result = asyncio.run(search(db, data))
        write(trace, result)
        if arm != "ash":
            print(ANSWER, compact(result["evidence"]), sep="\n")
    elif mode in ("answer", "submit") and trace.is_file() and all(isinstance(a, str) and a.strip() for a in data):
        prefix = "answers" if mode == "answer" else "fixed"
        write(folder / f"{prefix}{month}.json", data)
        print("done")
    else:
        raise ValueError("Check stage or submission")


def automatic_rows(folder, month):
    rows = json.loads((folder/"automatic.json").read_text(encoding="utf8"))[POINTS.index(month)]
    return [[[body] for body in records] for records in rows]


if __name__ == "__main__":
    logging.disable(logging.INFO)
    run(sys.argv[1], sys.argv[2], int(sys.argv[3]))
