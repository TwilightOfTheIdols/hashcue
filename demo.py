import argparse
import asyncio
import re
import tempfile
from pathlib import Path

from memory_chat import SYSTEM, chat_turn, memory_call, memory_session, ollama_tools
from memory_db import DEFAULT_DB
from ollama_local import CHAT_MODEL


TITLE = "Paris trip itinerary"
SECTION = "Eiffel Tower tickets"
BOOKING = "The Eiffel Tower summit tickets are for 4:00 p.m. on May 18."
CUE = "the windy one"
SOURCE = 'For my Paris trip, I call the Eiffel Tower ticket reservation "the windy one".'
QUESTION = "What time was the windy one?"
DISTRACTORS = {
    "Paris rooftop tour": {"Viewing deck": "The windy outdoor viewing deck tour starts at 11:00 a.m."},
    "Chicago lakefront itinerary": {"Boat tour": "The tour on the windy lake starts at 1:30 p.m."},
    "Beach picnic": {"Lunch": "We moved the windy picnic to 3:00 p.m. on Saturday."},
}


async def seed(session, booking=BOOKING):
    target = await memory_call(session, "remember", {
        "title": TITLE,
        "sections": {SECTION: booking, "Food": "Try buckwheat galettes near Montparnasse."},
    })
    for title, sections in DISTRACTORS.items():
        await memory_call(session, "remember", {"title": title, "sections": sections})
    return await memory_call(session, "read_memory", {"memory_id": target["memory_id"]})


async def rank(session, label):
    result = await memory_call(session, "recall", {"query": QUESTION})
    matches = result["matches"]
    print(f"\n{label}")
    for index, match in enumerate(matches, 1):
        cue = " ".join(match["matched_cue"].split())
        print(f"  {index}. {match['score']:.4f}  {match['title']}  |  {cue[:100]}")
    return matches


async def check_duplicates(db):
    sections = {SECTION: BOOKING, "Food": "Try buckwheat galettes near Montparnasse."}
    async with memory_session(db) as session:
        initial, repeat = await asyncio.gather(*(
            memory_call(session, "remember", {"title": TITLE, "sections": sections})
            for _ in range(2)
        ))
        memory_id = initial["memory_id"]
        if {initial["status"], repeat["status"]} != {"saved", "already_saved"} or repeat["memory_id"] != memory_id:
            raise RuntimeError("An exact repeat did not reuse the original memory.")

        paraphrase = await memory_call(session, "remember", {
            "title": "Paris vacation notes",
            "sections": {
                "Summit reservation": "On May 18, go to the top of the Eiffel Tower at 4 p.m.",
                "Food to try": "Buckwheat galettes around Montparnasse.",
            },
        })
        if paraphrase["status"] != "possible_duplicate" or paraphrase["similar_memories"][0]["memory_id"] != memory_id:
            raise RuntimeError("The paraphrase did not return the original memory for review.")

        other_trip = {"title": TITLE, "sections": {
            **sections, SECTION: "The Eiffel Tower summit tickets are for 9:00 a.m. on August 12.",
        }}
        review = await memory_call(session, "remember", other_trip)
        separate = await memory_call(session, "remember", {
            **other_trip, "save_if_similar": True, "distinct_from_memory_id": memory_id,
            "distinction": "A separate reservation for August 12, not May 18.",
        })
        results = await memory_call(session, "recall", {"query": "Paris trip itinerary"})
        if (review["status"] != "possible_duplicate" or separate["status"] != "saved"
                or {hit["memory_id"] for hit in results["matches"]} != {memory_id, separate["memory_id"]}
                or len(results["matches"]) != 2):
            raise RuntimeError("The similarity check did not preserve two separate bookings.")
        print("\nDuplicate check: an exact retry reused its ID, a paraphrase paused, and a confirmed second trip was saved separately.")


async def demo(directory, model):
    await check_duplicates(directory / "duplicate-check.sqlite3")
    db = directory / "separate-cue.sqlite3"
    async with memory_session(db) as session:
        initial = await seed(session)
        await rank(session, "Before the nickname is saved")
        section_id = next(item["section_id"] for item in initial["sections"] if item["label"] == SECTION)
        if model:
            answer, calls = await chat_turn(
                session, await ollama_tools(session), [{"role": "system", "content": SYSTEM}],
                f"{SOURCE} Please remember that nickname for the existing reservation.", model,
            )
            print(f"\n{model} later chat ({', '.join(name for name, _, _ in calls)}): {answer}")
            if not any(name == "add_cue" and result.get("added")
                       and result.get("memory_id") == initial["memory_id"]
                       and result.get("section_id") == section_id for name, _, result in calls):
                raise RuntimeError("The chat model did not attach the nickname to the intended section.")
        else:
            await memory_call(session, "add_cue", {
                "memory_id": initial["memory_id"], "section_id": section_id,
                "cue": CUE, "source": SOURCE,
            })

    async with memory_session(directory / "merged.sqlite3") as session:
        await seed(session, f'{BOOKING} The user calls this reservation "{CUE}".')
        await rank(session, "Nickname embedded together with the original section")

    async with memory_session(db) as session:
        matches = await rank(session, "Independent nickname cue after restarting the MCP server")
        best = matches[0]
        if best.get("section_id") != section_id or best.get("text") != BOOKING or not best.get("cue_source"):
            raise RuntimeError("The nickname did not retrieve the original section as the first result.")
        stored = await memory_call(session, "read_memory", {"memory_id": initial["memory_id"]})
        if stored != initial:
            raise RuntimeError("Adding a cue changed the original memory.")
        if model:
            answer, calls = await chat_turn(
                session, await ollama_tools(session), [{"role": "system", "content": SYSTEM}], QUESTION, model,
            )
            print(f"\n{model} fresh chat ({', '.join(name for name, _, _ in calls)}): {answer}")
            if not any(name == "recall" for name, _, _ in calls) or not re.search(
                r"\b(?:4(?::00)?\s*p\.?\s*m\.?|16:00)\b", answer, re.IGNORECASE
            ) or re.search(r"\b(?:1:30|3:00|11:00)\b", answer):
                raise RuntimeError("The fresh chat did not answer with the specific reservation time alone.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare late cues with merging the cue into a memory.")
    parser.add_argument("--model", default=CHAT_MODEL)
    parser.add_argument("--retrieval-only", action="store_true", help="Run the comparison without a chat model.")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix=".memory-demo-", dir=DEFAULT_DB.parent) as directory:
        asyncio.run(demo(Path(directory), None if args.retrieval_only else args.model))
