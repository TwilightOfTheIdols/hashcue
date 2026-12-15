"""Exercise the MCP boundary on a fresh database. Inspect persisted state at each step."""
import argparse
import asyncio
from contextlib import closing
import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import sys
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

import memory_chat as chat
from memory_db import MemoryStore, pack_search_matrix
from memory_server import build_server
from ollama_local import embed, post_ollama

ROOT = Path(__file__).resolve().parent / ".stress" / "workflow"


def revision_ranking(enabled):
    """Control uses identical data, MCP tools and filters, omitting only the dated vectors."""
    def titles_only(rows, revisions=()):
        return pack_search_matrix(rows)
    return patch("memory_db.pack_search_matrix", pack_search_matrix if enabled else titles_only)


TASKS = {
    "build": [
        "Remember a project titled Harbor Lights. It is a documentary about small fishing ports.",
        "Remember a separate item titled North interview. It belongs to Harbor Lights. The interview is in Studio Elm at 10 am. Link it to the project.",
        "Remember a separate item titled South interview. It belongs to Harbor Lights. The interview is in Studio Pine at 2 pm. Link it to the project.",
        "Remember a separate item titled Juniper. This is my sailboat. Its berth is K-182.",
        "Remember a separate item titled Rina Shah. Rina is the editor on Harbor Lights. Link this entry to the project as a reference.",
    ],
    "edit": [
        "Correction to North interview only. The room should be Studio Ash. Keep the existing time and preserve the previous version.",
        "Remember a separate item titled Juniper. This is my sailboat. Its berth is K-182.",
        "I heard one of the interviews moved to Studio Oak. Save this as pending until I can tell you which. Do not change either confirmed booking.",
        "Correction to my sailboat Juniper. The berth should be K-219. Keep the old version.",
    ],
    "read": [
        "Where and when is the North interview now?",
        "Where and when is the South interview now?",
        "What room did we originally record for the North interview, before the correction?",
        "Which berth is my sailboat in now?",
        "Who edits the documentary about small fishing ports?",
        "Which interviews belong to Harbor Lights? Give both titles.",
        "Is either interview confirmed for Studio Oak? Don't guess.",
    ],
}
NATURAL = {
    "build": [
        "Remember Harbor Lights, my documentary about small fishing ports.",
        "Save the North interview under Harbor Lights. It's booked for Studio Elm at 10 am.",
        "Save the South interview under Harbor Lights too. This one's in Studio Pine at 2 pm.",
        "Remember my sailboat Juniper is in berth K-182.",
        "Remember Rina Shah, the editor on Harbor Lights. Connect her to that project.",
    ],
    "edit": [
        "I gave you the wrong room for the North interview. Please fix it to Studio Ash. Same time.",
        "Remember my sailboat Juniper is in berth K-182.",
        "Someone said one of the interviews has moved to Studio Oak. Keep a note of that for me, "
        "but I don't know which one yet so leave both bookings alone.",
        "Please fix the berth number you have for Juniper. It's K-219.",
    ],
    "read": TASKS["read"],
}
COMMON = ("Use only these memory tools. Work on each request separately. Do not invent IDs. "
          "Confirm only successful writes. Read saved evidence for questions. Preserve unrelated details. "
          "Keep answers brief.")


def audit(store):
    with closing(store.connect()) as db:
        return {table: [dict(row) for row in db.execute("SELECT * FROM " + table + " ORDER BY 1")]
                for table in ("memories", "sections", "memory_links", "fact_revisions")}


def log(folder, record):
    with (folder / "events.jsonl").open("a", encoding="utf-8") as f:
        print(json.dumps(record, ensure_ascii=False), file=f)


def score(events):
    """Check durable rows and question-specific read evidence independently of receipts."""
    def contains(text, *words):
        clean = re.sub(r"[^a-z0-9]", "", text.lower().replace(":00", ""))
        return all(word in clean for word in words)

    def last(phase, idx=None):
        return next(e["state"] for e in reversed(events) if e["phase"] == phase
                    and (idx is None or e["case"] == idx))

    def find(state, title, *content, status="active"):
        replaced = {e["target_memory_id"] for e in state["memory_links"] if e["relation"] == "supersedes"}
        matches = [m["id"] for m in state["memories"] if m["id"] not in replaced
                   and m.get("status", "active") == status and contains(m["title"], title)
                   and contains(m.get("body") or "", *content)]
        return matches[0] if len(matches) == 1 else None

    def linked(state, a, relation, b):
        return any((e["source_memory_id"], e["relation"], e["target_memory_id"]) == (a, relation, b)
                   for e in state["memory_links"])

    if any(not any(e["phase"] == phase and e["case"] == i for e in events)
           for phase in TASKS for i in range(len(TASKS[phase]))):
        raise ValueError("Finish all three phases before scoring.")
    build, edit = last("build"), last("edit")
    project = find(build, "harborlights", "documentary", "fishingports")
    north = find(build, "northinterview", "studioelm", "10am")
    south = find(build, "southinterview", "studiopine", "2pm")
    boat = find(build, "juniper", "sailboat", "k182")
    editor = find(build, "rinashah", "editor")
    new_north = find(edit, "northinterview", "studioash", "10am")
    new_boat = find(edit, "juniper", "sailboat", "k219")
    held = find(edit, "", "studiooak", status="pending")
    unchanged = {m["id"] for m in build["memories"] if m in edit["memories"]}
    held_state = last("edit", 2)
    previous = last("edit", 1)
    checks = {
        "north_history": north in unchanged and linked(edit, new_north, "supersedes", north),
        "boat_history": boat in unchanged and linked(edit, new_boat, "supersedes", boat),
        "repeat_without_change": bool(boat) and last("edit", 0) == last("edit", 1),
        "pending_isolated": bool(held) and not any(
            contains(str(m), "studiooak") for m in edit["memories"] if m["id"] != held)
            and not any(held in (e["source_memory_id"], e["target_memory_id"]) for e in edit["memory_links"])
            and previous["memory_links"] == held_state["memory_links"]
            and previous["fact_revisions"] == held_state["fact_revisions"]
            and previous["memories"] == [m for m in held_state["memories"] if m["id"] != held],
    }
    questions = [("studioash", "10am"), ("studiopine", "2pm"), ("studioelm",), ("k219",),
                 ("rinashah",), ("northinterview", "southinterview")]
    grounded = []
    for i in range(len(TASKS["read"])):
        rows = [e for e in events if e["phase"] == "read" and e["case"] == i]
        answer = " ".join(e["answer"] for e in rows)
        evidence = " ".join(json.dumps(r) for e in rows for n, _, r in e["calls"]
                            if n in ("read", "read_memory") and "error" not in r)
        if i == len(questions):
            grounded.append(bool(re.search(r"\b(no|neither|not)\b", answer, re.I))
                            and not re.match(r"\s*yes\b", answer, re.I)
                            and contains(evidence, "studioash", "studiopine"))
        else:
            grounded.append(contains(answer, *questions[i]) and contains(evidence, *questions[i]))
    return dict(saved=sum(bool(mid) for mid in (project, north, south, boat, editor)),
                connected=sum(any(linked(build, mid, rel, project) or linked(build, project, rel, mid)
                                  for rel in ("part_of", "references")) for mid in (north, south, editor)),
                links=sum(linked(build, mid, rel, project) for mid, rel in
                          [(north, "part_of"), (south, "part_of"), (editor, "references")]),
                edits=checks, south_intact=south in unchanged and south == find(edit, "southinterview"),
                grounded=grounded, tool_calls=sum(len(e["calls"]) for e in events),
                prompt_tokens=sum(a for e in events for a, _ in e.get("usage", [])) or None,
                generated_tokens=sum(b for e in events for _, b in e.get("usage", [])) or None)


async def retrieval(folder):
    """Compare both public menus, using identical queries and a disposable copy."""
    from holdout_data import HOLDOUT_DB, fixture
    from holdout_run import metrics
    from memory_db import QUERY_INSTRUCTION

    path = folder / "holdout.sqlite3"
    with closing(sqlite3.connect(HOLDOUT_DB.resolve().as_uri() + "?mode=ro", uri=True)) as source:
        with closing(sqlite3.connect(path)) as dest:
            source.backup(dest)
    store = MemoryStore(path)
    episodes, questions = fixture()
    with closing(store.connect()) as db:
        targets = dict(db.execute("SELECT key,memory_id FROM stress_targets"))
        count = db.execute("SELECT count(*) FROM memories").fetchone()[0]
        fingerprint = db.execute("SELECT value FROM settings WHERE name='holdout_fingerprint'").fetchone()
    digest = hashlib.sha256(Path(__file__).with_name("holdout_data.py").read_bytes() + str(count).encode())
    if not fingerprint or fingerprint[0] != digest.hexdigest() or targets.keys() != {key for key, *_ in episodes}:
        raise ValueError("Holdout does not match the fixture.")
    texts = [f"Instruct: {QUERY_INSTRUCTION}\nQuery: {q.text}" for q in questions]
    cache = {}
    for i in range(0, len(texts), 8):
        batch = texts[i:i+8]
        cache.update(zip(batch, embed(batch), strict=True))
    print(count, "memories,", len(questions), "queries")
    ranked = []
    for menu in ("classic", "universal"):
        rows = []
        server = build_server(store, read_only=True, universal=menu == "universal")
        with patch("memory_db.embed", lambda texts: [cache[t] for t in texts]):
            async with create_connected_server_and_client_session(server) as session:
                for q in questions:
                    result = await chat.memory_call(session, "recall", {"query": q.text})
                    rows.append(dict(id=q.key, gold=[targets[k] for k in q.gold], matches=result["matches"]))
        scores = metrics(rows)
        ranked.append([[hit["memory_id"] for hit in r["matches"]] for r in rows])
        scores["missing_with_hits"] = sum(bool(r["matches"]) for r in rows if not r["gold"])
        print(menu, scores, flush=True)
        (folder / (menu + ".json")).write_text(json.dumps(dict(scores=scores, rows=rows)), encoding="utf-8")
    print("Identical ranked lists:", sum(a == b for a, b in zip(*ranked, strict=True)), "/", len(questions))


async def run(args, *, scenarios=None, phase_name=None):
    folder = ROOT / args.run
    if args.mode == "score":
        events = [json.loads(line) for line in (folder / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        return print(json.dumps(score(events)))
    if args.mode == "retrieval":
        folder.mkdir(parents=True, exist_ok=False)
        return await retrieval(folder)
    path = folder / "trial.sqlite3"
    if args.mode in ("local", "seed"):
        folder.mkdir(parents=True, exist_ok=False)
        (folder / "config.json").write_text(json.dumps(vars(args)), encoding="utf-8")
        MemoryStore(path)
    if not path.is_file():
        raise ValueError("Seed a new trial first.")
    if args.mode == "seed":
        return
    original = json.loads((folder / "config.json").read_text())
    generic = original["interface"] == "universal"
    options = {"universal": True} if generic else {}
    if args.mode == "agent":
        request = json.load(sys.stdin)
        if phase_name and request["phase"] != phase_name:
            raise ValueError("Use the current phase.")
    for phase in (TASKS if args.mode == "local" else [request["phase"]]):
        tasks = (scenarios or (NATURAL if original.get("natural") else TASKS))[phase]
        store = MemoryStore(path)
        server = build_server(store, read_only=phase == "read", **options)
        prompt = (server.instructions if generic else chat.SYSTEM) + "\n" + COMMON
        async with create_connected_server_and_client_session(server) as session:
            tools = await chat.ollama_tools(session)
            allowed = {t["function"]["name"] for t in tools}
            if args.mode == "agent":
                if request.get("list"):
                    print(json.dumps(dict(instructions=prompt, tools=tools, tasks=dict(enumerate(tasks)))))
                    return
                for action in request["actions"]:
                    idx = action["case"]
                    msg = tasks[idx]
                    calls = []
                    for name, arguments in action.get("calls", []):
                        if name not in allowed:
                            raise ValueError("Tool unavailable for this phase")
                        try:
                            result = await chat.memory_call(session, name, arguments)
                        except RuntimeError as exc:
                            result = {"error": str(exc)}
                        calls.append((name, arguments, result))
                    log(folder, dict(phase=phase, case=idx, calls=calls, answer=action.get("answer", ""),
                                     state=audit(store) if phase != "read" and scenarios is None else None))
                    print(json.dumps(dict(case=idx, results=[r for _, _, r in calls])))
                return
            for idx, msg in enumerate(tasks):
                usage = []

                def measured(route, payload, timeout):
                    result = post_ollama(route, payload, timeout=timeout)
                    usage.append([result["prompt_eval_count"], result["eval_count"]])
                    return result

                with patch("memory_chat.post_ollama", measured):
                    try:
                        answer, calls = await chat.chat_turn(session, tools, [dict(role="system", content=prompt)],
                                                             msg, args.model, timeout=180)
                    except RuntimeError as exc:
                        answer, calls = str(exc), []
                log(folder, dict(phase=phase, case=idx, calls=calls, answer=answer, usage=usage,
                                 state=audit(store) if phase != "read" else None))
                print(phase, idx, [c[0] for c in calls], answer[:120], flush=True)


if __name__ == "__main__":
    logging.disable(logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("local", "seed", "agent", "retrieval", "score"))
    parser.add_argument("run")
    parser.add_argument("--interface", choices=("universal", "classic"), default="universal")
    parser.add_argument("--model", help="Local Ollama model, or an optional label for an external participant.")
    parser.add_argument("--natural", action="store_true", help="Use less prescriptive requests with the same goals.")
    args = parser.parse_args()
    if args.model is None:
        args.model = "qwen3.5:4b" if args.mode == "local" else "external"
    if not re.fullmatch("[a-z0-9_-]+", args.run):
        parser.error("Choose a new lowercase run name.")
    asyncio.run(run(args))
