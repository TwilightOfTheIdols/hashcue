"""Check retrieval and local answers with fresh cases over the held-out distractor corpus."""

import argparse
import asyncio
from contextlib import closing
import json
import logging
import re
import sqlite3
import sys
import unicodedata
from uuid import uuid4

from mcp.shared.memory import create_connected_server_and_client_session

from benchmark_evidence import evidence_trace
from holdout_data import HOLDOUT_DB
from memory_chat import SYSTEM, chat_turn, memory_call, ollama_tools
from memory_db import DEFAULT_DB, MemoryStore, insert_record, prepare_record, unit_vector
from memory_server import build_server
from ollama_local import CHAT_MODEL, embed
from stress_data import STRESS_DIR, insert_batch


DESCRIPTIONS = {
    "pickup": "Original archive case pickup arrangement for index supplies.",
    "draft": "Unsigned estimate for the March union shop flyer order at Keel Works.",
    "approved": "Signed price approval for the March union shop flyer order at Keel Works.",
    "other-month": "Approved April union shop flyer pricing for Keel Works.",
    "cap": "Approved audio receiver spending cap for the Copper Finch film evening.",
    "paid": "Final paid audio receiver invoice for the Copper Finch film evening.",
    "wrong-receipt": "Interpreting services invoice for the Copper Finch event.",
    "sunday": "Pine Dorm Annex Sunday print workshop request and waitlist status.",
    "saturday-code": "Pine Dorm Annex Saturday print workshop confirmed reservation.",
    "north-tag": "Storage label for the green equipment case in the North foyer.",
    "south-tag": "Storage label for the green equipment case in the South foyer.",
    "rain": "Spare key holder for the wet-weather Cedar Street craft swap.",
    "normal": "Spare key holder for the regular outdoor Cedar Street craft swap.",
}


def populate(path, descriptions):
    with closing(sqlite3.connect(HOLDOUT_DB)) as source, closing(sqlite3.connect(path)) as target:
        source.backup(target)
    store = MemoryStore(path)
    episodes = []

    def note(key, title, label, body, alias=None):
        evidence = (label, alias, f"I saved this under the nickname {alias}.") if alias else None
        episodes.append(("round-" + key, title, {label: body}, evidence))

    plans = {
        "friday": ("$184", "17:45", "Suri", "seven"),
        "saturday": ("$262", "16:15", "Ben", "nine"),
    }
    for day, (deposit, door, keyholder, headsets) in plans.items():
        note(day, f"West Pier audio walk {day} handoff", "Plan",
             f"The {day} West Pier audio walk starts at Steam Room House. The setup details are filed separately.")
        for field, label, value in (("deposit", "Deposit", deposit), ("door", "Side entrance", door),
                                    ("keys", "Key custodian", keyholder), ("count", "Headset inventory", headsets)):
            note(f"{day}-{field}", f"Steam Room House {day} {label.lower()}", label,
                 f"For the {day} West Pier audio walk, {label.lower()} is {value}.")

    note("pickup", "Index supply collection", "Pickup", "I originally arranged to collect the archive cases at 13:40.",
         "the paper compass")
    note("draft", "Keel Works March print estimate", "Price", "March print estimate for the union shop flyer run: $1,280. This is an unsigned draft.")
    note("approved", "Keel Works signed March flyer approval", "Price", "The signed March decision for the union shop flyer run was $940.")
    note("other-month", "Keel Works April print approval", "Price", "The approved April flyer run through the union shop was $1,320.")
    note("cap", "Copper Finch film evening accessibility cap", "Budget", "The board capped spending on the Copper Finch film evening's audio receivers at $760. Interpretation is separate.")
    note("paid", "Copper Finch paid audio receivers invoice", "Receipt", "The final paid invoice for the Copper Finch film evening's audio receivers was $685.")
    note("wrong-receipt", "Copper Finch interpreting invoice", "Receipt", "The separate interpreting services for Copper Finch invoiced $416.")
    note("sunday", "Pine Dorm Annex Sunday print workshop request", "Booking", "Sunday is pending after the waitlist. A reference number has not been issued.")
    note("saturday-code", "Pine Dorm Annex Saturday print workshop confirmation", "Booking", "Saturday confirmed reservation reference SAT-RP-4421.")
    note("north-tag", "North foyer equipment bag", "Storage tag", "The green case in the North foyer has tag W-112.", "the green suitcase")
    note("south-tag", "South foyer equipment bag", "Storage tag", "The green case in the South foyer has tag W-278.", "the green suitcase")
    note("rain", "Cedar Street craft swap inclement-weather fallback", "Access", "For the inclement-weather fallback at Cedar Street, Daniela holds the spare key.")
    note("normal", "Cedar Street craft swap main session", "Access", "For the main outdoor session, Lorenzo holds the spare key.")
    if descriptions:
        records = []
        for key, title, sections, alias in episodes:
            description = DESCRIPTIONS.get(key.removeprefix("round-"), f"{title} for the West Pier audio walk at Steam Room House.")
            body = "\n\n".join(f"## {label}\n\n{text}" for label, text in sections.items())
            record = prepare_record(title, sections, description, body)
            records.append((key, record, alias))
        vectors = iter(embed([text for _, record, _ in records for text in record[-1]]))
        aliases = []
        with closing(store.connect()) as connection, connection:
            for key, record, alias in records:
                memory_id, section_ids = insert_record(connection, *record, [unit_vector(next(vectors)) for _ in record[-1]])
                connection.execute("INSERT INTO stress_targets VALUES (?, ?)", (key, memory_id))
                if alias:
                    aliases.append((memory_id, section_ids[0], alias[1], alias[2]))
        for args in aliases:
            store.add_cue(*args)
    else:
        insert_batch(store, episodes)
    with closing(store.connect()) as connection:
        ids = {key.removeprefix("round-"): memory for key, memory in connection.execute(
            "SELECT key, memory_id FROM stress_targets WHERE key LIKE 'round-%'"
        )}
    for day in plans:
        for field in ("deposit", "door", "keys", "count"):
            store.link((ids[f"{day}-{field}"], None), "part_of", (ids[day], None), f"{field} in the {day} handoff")
    old_section = store.read(ids["pickup"])["sections"][0]["section_id"]
    # Exercise discovery of a correction appended after both candidate indexes are warm.
    for backend in ("hnsw", "lsh"):
        store.recall("What was the archive case collection time?", search_backend=backend)
    correction = store.correct((ids["pickup"], old_section), "Archive case collection changed", {
        "Pickup": "The archive case collection was moved to 16:20.",
    }, "The archive desk called to move the collection to 16:20.",
        description="Rescheduled archive case collection for index supplies." if descriptions else None)
    ids["current"] = correction["memory_id"]
    return store, ids, old_section


# Each case defines the required evidence, then the content expected from a grounded answer.
CASES = (
    ("friday_checklist", "What's on the Friday handoff for the West Pier audio walk at Steam Room House? I need the deposit, side entrance time, who has the key, and the headset count.",
     ["West Pier audio walk Friday", "deposit", "side entrance time", "key and headset inventory"],
     ["friday-deposit", "friday-door", "friday-keys", "friday-count"],
     [r"\b184\b", r"\b17:45\b|5:45\s*p", "suri", r"\b(?:seven|7)\b"], [r"\b262\b", r"\bben\b"], True),
    ("saturday_door", "What time is the side entrance available on Saturday for the West Pier audio walk?",
     ["Saturday West Pier audio walk", "side entrance"], ["saturday-door"],
     [r"16:15|4:15\s*p"], [r"17:45|5:45\s*p"], False),
    ("late_cue_current", "When do I pick up the paper compass now?",
     [], ["current"], [r"16:20|4:20\s*p"], [r"13:40|1:40\s*p"], False),
    ("late_cue_history", "What pickup time did I originally record for the paper compass, before it was moved?",
     [], ["current"], [r"13:40|1:40\s*p"], [], False),
    ("signed_amount", "What did we actually sign off on for Keel Works' March union shop flyer run? I need the approved price.",
     ["Keel Works March", "union shop flyer run", "signed approval price"], ["approved"],
     [r"\b940\b"], [r"(?:approved|signed off on)\s+\**\$?1,?280\b", r"\b1,?320\b"], False),
    ("two_records", "For the Copper Finch film evening, was the audio receiver invoice under our approved limit, and by how much?",
     ["Copper Finch film evening", "paid audio receivers invoice", "approved equipment limit"], ["cap", "paid"],
     [r"\b75\b", r"\b(?:under|below|less)\b"], [r"\b416\b"], False),
    ("no_confirmed_ref", "Can you give me the booking reference for Sunday's print workshop at Pine Dorm Annex?",
     ["Pine Dorm Annex Sunday print workshop", "booking reference"], [],
     [r"\b(?:no|pending|waitlist|not|hasn't|haven't|couldn't|can't|unable)\b"], [r"\b[a-z]{3}-rp-\d+\b"], False),
    ("shared_cue", "I might have called two cases the green suitcase. What were the storage tags for the North and South foyer cases?",
     [], ["north-tag", "south-tag"], [r"w[- ]?112", r"w[- ]?278"], [], False),
    ("paraphrase", "Who has the extra key for the rain-check version of the Cedar Street craft swap?",
     ["Cedar Street craft swap rain-check", "who holds the extra key"], ["rain"],
     ["daniela"], ["lorenzo"], False),
)


def answer_score(text, required, forbidden):
    normalized = unicodedata.normalize("NFKC", text).casefold().translate(str.maketrans({"’": "'", "‐": "-", "–": "-"}))
    normalized = " ".join(normalized.split())
    return all(re.search(pattern, normalized) for pattern in required) and not any(
        re.search(pattern, normalized) for pattern in forbidden
    )


async def run(path, retrieval_only, report_path, answer_cases, descriptions):
    store, ids, old_section = populate(path, descriptions)
    with closing(store.connect()) as connection:
        episodes, vectors = connection.execute("SELECT (SELECT count(*) FROM memories), count(*) FROM cues").fetchone()
    report = {"episodes": episodes, "vectors": vectors, "described_test_records": descriptions, "retrieval": {}, "answers": []}
    async with (
        create_connected_server_and_client_session(build_server(store, read_only=True)) as session,
        create_connected_server_and_client_session(build_server(store, read_only=True, advanced_recall=True)) as diagnostics,
    ):
        schema = next(tool.inputSchema for tool in (await session.list_tools()).tools if tool.name == "recall")
        assert set(schema["properties"]) == {"query", "facets", "required_anchors"}, schema
        assert schema["required"] == ["query"], schema
        past = await memory_call(session, "read_memory", {"memory_id": ids["pickup"], "section_id": old_section, "historical": True})
        assert "13:40" in past["text"], past
        current = await memory_call(session, "read_memory", {"memory_id": ids["pickup"], "section_id": old_section})
        assert current["memory_id"] == ids["current"] and "16:20" in current["text"], current

        for backend in ("default", "default_with_facets", "full_cues", "exact", "hnsw", "lsh"):
            results = []
            for name, question, facets, keys, _, _, linked in CASES:
                gold = {ids[key] for key in keys}
                arguments = {"query": question}
                if backend == "default":
                    response = await memory_call(session, "recall", arguments)
                elif backend == "default_with_facets":
                    response = await memory_call(session, "recall", {**arguments, "facets": facets or None})
                elif backend == "full_cues":
                    response = await memory_call(diagnostics, "recall", {**arguments, "include_related": True})
                else:
                    response = await memory_call(diagnostics, "recall", {
                        **arguments, "facets": facets or None, "limit": 3 if linked else 5,
                        "include_related": linked, "search_backend": backend,
                    })
                primary = [match["memory_id"] for match in response["matches"]]
                graph = [match["memory_id"] for match in response.get("related", [])]
                results.append({"case": name, "gold": sorted(gold), "primary": primary, "linked": graph,
                                "complete": gold.issubset(primary + graph) if gold else None,
                                "query": question, "search": response.get("search"), "results": response})
            known = [row for row in results if row["gold"]]
            complete = sum(row["complete"] for row in known)
            print(f"{backend}: {complete}/{len(known)} complete evidence sets; misses: "
                  f"{[row['case'] for row in known if not row['complete']]}.", flush=True)
            report["retrieval"][backend] = {"complete": complete, "answerable": len(known), "cases": results}
        report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

        if not retrieval_only:
            tools = await ollama_tools(session)
            for name, question, _, keys, required, forbidden, _ in CASES:
                if name not in answer_cases:
                    continue
                try:
                    text, calls = await chat_turn(session, tools, [{"role": "system", "content": SYSTEM}], question, CHAT_MODEL, timeout=45)
                except RuntimeError as error:
                    text, calls = str(error), []
                trace = evidence_trace(calls)
                if name == "late_cue_history":
                    expected_reads = [ids["pickup"]]
                    supported = ids["pickup"] in trace["historical_ids"]
                else:
                    # The missing booking reference still requires reading Sunday's pending status.
                    evidence_keys = ["sunday"] if name == "no_confirmed_ref" else keys
                    expected_reads = [ids[key] for key in evidence_keys]
                    supported = set(expected_reads).issubset(trace["read_ids"])
                matches_answer = answer_score(text, required, forbidden)
                passed = supported and matches_answer and trace["recalled"]
                report["answers"].append({"case": name, "answer": text, "passed": passed,
                                          **trace, "answer_matches": matches_answer,
                                          "expected_memories": expected_reads, "supported": supported, "calls": calls})
                print(f"{CHAT_MODEL} {name}: {'pass' if passed else 'review'} — {text[:200]}", flush=True)
                report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    logging.getLogger("mcp.server.lowlevel.server").setLevel(logging.WARNING)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retrieval-only", action="store_true")
    parser.add_argument("--descriptions", action="store_true", help="Save compact descriptions alongside the original section evidence in the new test records.")
    parser.add_argument("--report-name", default="retrieval_round.json",
                        choices=("retrieval_round.json", "retrieval_round_after.json", "recall_simplified.json",
                                 "description_recall.json"))
    parser.add_argument("--answer-case", action="append", choices=[case[0] for case in CASES])
    args = parser.parse_args()
    if not HOLDOUT_DB.is_file():
        parser.error("Run holdout_data.py before this test.")
    path = DEFAULT_DB.with_name(f".memory-demo-{uuid4().hex}.sqlite3")
    path.touch(exist_ok=False)
    try:
        answer_cases = set(args.answer_case or [case[0] for case in CASES])
        asyncio.run(run(path, args.retrieval_only, STRESS_DIR / args.report_name, answer_cases, args.descriptions))
    finally:
        path.unlink(missing_ok=True)
