"""Exercise linked recall and corrections through MCP on a disposable database."""

import asyncio
from contextlib import closing
import sqlite3
from uuid import uuid4

from mcp.shared.memory import create_connected_server_and_client_session

from memory_chat import memory_call
from memory_db import DEFAULT_DB, SCHEMA, MemoryStore
from memory_server import build_server


PROJECTS = (
    ("Madrone print fair", "Friday", "Clay Street Hall", "$120", "3 to 6 p.m.", "Nika", "six"),
    ("Madrone print fair", "Saturday", "Clay Street Hall", "$240", "9 to 11 a.m.", "Perry", "four"),
    ("Tern archive showcase", "Tuesday", "Ellis Annex", "$175", "2 to 4 p.m.", "Anwar", "nine"),
    ("Tern archive showcase", "Wednesday", "Ellis Annex", "$290", "4 to 7 p.m.", "Kim", "three"),
    ("Juniper lantern exhibit", "Monday", "Beacon Library", "$145", "10 a.m. to noon", "Omar", "eight"),
    ("Juniper lantern exhibit", "Thursday", "Beacon Library", "$320", "5 to 8 p.m.", "Ruth", "five"),
)


async def save(session, title, sections):
    data = {"title": title, "sections": sections}
    result = await memory_call(session, "remember", data)
    if result["status"] == "possible_duplicate":
        reviewed = await memory_call(session, "read_memory", {
            "memory_id": result["similar_memories"][0]["memory_id"],
        })
        assert reviewed["title"] != title or {s["label"]: s.get("body") for s in reviewed.get("sections", [])} != sections
        result = await memory_call(session, "remember", {
            **data, "save_if_similar": True, "distinct_from_memory_id": reviewed["memory_id"],
            "distinction": f"Separate test fixture: {title}, not {reviewed['title']}.",
        })
    assert result["status"] == "saved", result
    return result


async def reject(session, tool, kwargs, expected):
    try:
        await memory_call(session, tool, kwargs)
    except RuntimeError as error:
        assert expected in str(error), str(error)
    else:
        raise AssertionError(f"{tool} accepted an invalid request")


async def build_projects(session):
    plans = []
    for project, day, venue, deposit, hours, custodian, frames in PROJECTS:
        name = f"{day} {project} setup"
        plan = await save(session, name, {"Plan": f"Handoff checklist for the {project} at {venue} on {day}."})
        entries = {}
        for label, value in (("Deposit", deposit), ("Side door hours", hours),
                             ("Key custodian", custodian), ("Backdrop frames", frames)):
            item = await save(session, f"{venue} {day} {label.lower()}", {
                label: f"For the {day} {project} at {venue}, {label.lower()} is {value}.",
            })
            arguments = {"source_memory_id": item["memory_id"], "source_section_id": item["sections"][0]["section_id"],
                         "target_memory_id": plan["memory_id"], "relation": "part_of",
                         "evidence": f"The {day} setup checklist explicitly includes {label.lower()}."}
            link = await memory_call(session, "link_memory", arguments)
            assert link["added"]
            if not plans and label == "Deposit":
                repeated = await memory_call(session, "link_memory", arguments)
                assert not repeated["added"] and repeated["id"] == link["id"]
            entries[label] = item
        plans.append((name, venue, plan, entries))
    return plans


async def compare_recall(session, plans):
    totals = {"vector_top3": 0, "vector_top10": 0, "linked": 0}
    linked_counts = []
    for name, venue, plan, entries in plans:
        query = f"For the {name} at {venue}, what are the deposit, side door hours, key custodian, and backdrop frame count?"
        gold = {item["memory_id"] for item in entries.values()}
        plain = {}
        for limit in (3, 10):
            response = await memory_call(session, "recall", {"query": query, "limit": limit})
            plain[limit] = {hit["memory_id"] for hit in response["matches"]}
            totals[f"vector_top{limit}"] += gold.issubset(plain[limit])
        expanded = await memory_call(session, "recall", {
            "query": query, "limit": 3, "include_related": True, "related_limit": 8,
        })
        related = {hit["memory_id"] for hit in expanded["related"]
                   if hit["via"]["direction"] == "incoming"
                   and hit["via"].get("plan", {}).get("memory_id") == plan["memory_id"]}
        all_candidates = {hit["memory_id"] for hit in expanded["matches"] + expanded["related"]}
        linked_counts.append(len(all_candidates))
        totals["linked"] += gold.issubset(all_candidates)
        assert gold.issubset(all_candidates), (name, expanded)
        assert related.issubset(gold), (name, related - gold)
        actual_links = await memory_call(session, "list_memory_links", {"memory_id": plan["memory_id"]})
        assert {entry["neighbor"]["memory_id"] for entry in actual_links["links"]} == gold
        print(f"{name}: vector top 3 {len(gold & plain[3])}/4, top 10 {len(gold & plain[10])}/4, with links 4/4")
    print(f"Complete checklists across {len(plans)} scenarios: {totals}")
    print(f"Linked results returned {min(linked_counts)} to {max(linked_counts)} distinct memories per scenario.")


async def check_corrections(session, plan, entries):
    hours = entries["Side door hours"]
    old_id = hours["memory_id"]
    old_section = hours["sections"][0]["section_id"]
    plan_id = plan["memory_id"]
    source = "Friday's side door hours changed to 4 to 7 p.m. per the venue manager."
    await memory_call(session, "add_cue", {"memory_id": old_id, "section_id": old_section,
                                          "cue": "the print fair side door", "source": "I call that the print fair side door."})
    budget = await save(session, "Friday grant worksheet provenance", {"Source": "The worksheet cites the initial door-hours note."})
    await memory_call(session, "link_memory", {
        "source_memory_id": budget["memory_id"], "target_memory_id": old_id, "target_section_id": old_section,
        "relation": "derived_from", "evidence": "The worksheet copied the original note before it changed.",
    })
    await reject(session, "link_memory", {
        "source_memory_id": plan_id, "source_section_id": old_section, "target_memory_id": old_id,
        "relation": "references", "evidence": "Invalid section ownership for the regression check.",
    }, "does not belong")
    await reject(session, "link_memory", {
        "source_memory_id": plan_id, "target_memory_id": old_id, "target_section_id": old_section,
        "relation": "part_of", "evidence": "An intentionally invalid containment cycle.",
    }, "containment cycle")

    args = {"memory_id": old_id, "section_id": old_section, "title": "Friday door-hours update",
            "sections": {"Side door hours": "The Friday side door is staffed from 4 to 7 p.m."}, "evidence": source}
    first, repeat = await asyncio.gather(*(memory_call(session, "correct_memory", args) for _ in range(2)))
    assert {first["status"], repeat["status"]} == {"corrected", "already_corrected"}
    assert first["memory_id"] == repeat["memory_id"] and first["correction"]["id"] == repeat["correction"]["id"]
    latest = await memory_call(session, "correct_memory", {
        "memory_id": first["memory_id"], "section_id": first["section_id"], "title": "Friday door-hours final update",
        "sections": {"Side door hours": "The Friday side door is staffed from 5 to 8 p.m."},
        "evidence": "The manager moved the start to 5 p.m. and extended it to 8 p.m.",
    })
    await reject(session, "correct_memory", {**args, "sections": {"Side door hours": "Wrong replacement."}},
                 "already has a correction")
    expense = entries["Deposit"]
    whole = await memory_call(session, "correct_memory", {
        "memory_id": expense["memory_id"], "title": "Friday deposit corrected",
        "sections": {"Deposit": "The revised deposit for Friday is $135."},
        "evidence": "The venue sent a corrected quote for the same Friday setup.",
    })
    state = (old_id, old_section, plan_id, budget["memory_id"], latest["memory_id"], whole["memory_id"])
    return state


async def after_restart(session, state):
    old_id, old_section, plan_id, budget_id, latest_id, deposit_id = state
    previous = {"memory_id": old_id, "section_id": old_section}
    historical = await memory_call(session, "read_memory", {**previous, "historical": True})
    assert "3 to 6 p.m." in historical["text"]
    current = await memory_call(session, "read_memory", previous)
    assert current["memory_id"] == latest_id and "5 to 8 p.m." in current["text"]
    preserved = await memory_call(session, "read_memory", {"memory_id": old_id})
    assert preserved["memory_id"] == old_id and "5 to 8 p.m." in preserved["sections"][0]["body"]
    recall = await memory_call(session, "recall", {"query": "When is the print fair side door staffed?", "strategy": "shortlist"})
    assert len(recall["matches"]) == 1 and recall["matches"][0]["memory_id"] == latest_id
    assert "5 to 8 p.m." in recall["matches"][0]["text"]
    plan_links = await memory_call(session, "list_memory_links", {"memory_id": plan_id})
    neighbor_ids = {link["neighbor"]["memory_id"] for link in plan_links["links"]}
    assert latest_id in neighbor_ids and deposit_id in neighbor_ids and old_id not in neighbor_ids
    latest_links = await memory_call(session, "list_memory_links", {"memory_id": latest_id})
    assert any(link["relation"] == "part_of" and link["neighbor"]["memory_id"] == plan_id
               for link in latest_links["links"])
    provenance = await memory_call(session, "list_memory_links", {"memory_id": budget_id})
    assert provenance["links"][0]["neighbor"]["memory_id"] == old_id
    assert provenance["links"][0]["current_target"]["memory_id"] == latest_id
    print("After restart: old alias and plan links resolve to current records; historical reads and citations preserve the original.")


async def demo(path):
    # Start with the existing schema so the graph migration runs over a database containing data.
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE memories (id INTEGER PRIMARY KEY, title TEXT NOT NULL)")
        connection.executescript(SCHEMA)
        connection.execute("INSERT INTO memories(title) VALUES ('Existing note')")
        connection.execute("INSERT INTO sections(memory_id, label, body) VALUES (1, 'Note', 'Retained on opening')")
    store = MemoryStore(path)
    async with create_connected_server_and_client_session(build_server(store, advanced_recall=True)) as session:
        existing = await memory_call(session, "read_memory", {"memory_id": 1})
        assert existing["sections"][0]["body"] == "Retained on opening"
        plans = await build_projects(session)
        await compare_recall(session, plans)
        competing_plans = [{"memory_id": plan["memory_id"]} for _, _, plan, _ in plans[:2]]
        assert store.related(competing_plans) == [], "Tied plan seeds must not expand into a combined checklist."
        print("Two equally supported plans stayed separate without expanding either checklist.")
        state = await check_corrections(session, plans[0][2], plans[0][3])
    async with create_connected_server_and_client_session(build_server(MemoryStore(path), advanced_recall=True)) as session:
        await after_restart(session, state)


if __name__ == "__main__":
    database = DEFAULT_DB.with_name(f".memory-demo-{uuid4().hex}.sqlite3")
    database.touch(exist_ok=False)
    try:
        asyncio.run(demo(database))
    finally:
        database.unlink(missing_ok=True)
