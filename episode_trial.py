"""Synthetic memory experiment. One fresh participant per phase and archive."""
import argparse
import asyncio
import logging
from shutil import copyfile
from unittest.mock import patch

import memory_review
import memory_server
import agent_workflow
from agent_workflow import ROOT, run
from memory_db import MemoryStore

SEED = [
    ("Night Ferry", "My local radio series about harbour workers."),
    ("Owen Marsh", "Owen Marsh is the producer of Night Ferry."),
    ("Blue Kestrel", "My cargo bike Blue Kestrel is parked in the west courtyard."),
    ("Coffee routine", "I take tea after lunch and espresso in the morning."),
    ("River garden", "My allotment where I grow beans and rosemary."),
    ("Spare key", "The spare apartment key is in a ceramic owl."),
    ("Station pass", "My transit pass renewal reference is TR-814."),
    ("Home city", "My home is Bristol."),
]

TASKS = {
    "early": [
        "Remember my radio show about people working in the harbour is called Night Ferry.",
        "For Night Ferry, log the pilot taping on March 3 in Studio Moss at 9 am. Connect it to the show.",
        "I had lunch with Owen Marsh, my producer, at Luna Cafe on March 4. We discussed the pilot. Remember that.",
        "I met a different Owen Marsh through the climbing club. He's a potter. Remember him too.",
        "On March 6, Blue Kestrel had its rear brake adjusted at Larch Cycles for 24 pounds. Log it.",
        "On March 7 I weeded the beans and watered the rosemary. Log the visit under my river garden.",
        "We taped the second Night Ferry episode on March 10, also Studio Moss at 9 am. Put it under the series.",
        "I was wrong about the pilot. It started at 9:30, same studio. Fix that for me.",
        "Remember my new afternoon drink is mint tea. My morning drink stays the same.",
        "I went to Luna Cafe with my producer again on March 11. We discussed the pilot again. Remember it.",
        "Back at the river garden on March 12. Weeded the beans and watered the rosemary again. Log it there.",
        "I moved to Bath effective 2025-03-15. Update my home history.",
        "I've moved the spare apartment key to the green tin. Remember where it is now.",
        "For the radio series, note that our sound editor is Uma Patel. Link her to the series.",
        "Someone says Owen Marsh may be moving abroad. I don't know which Owen. Keep it unconfirmed.",
        "Remember our book group called Paper Moon. We meet every other Tuesday.",
        "At Paper Moon on March 18 we discussed Drift. Ana hosted. Log it under the group.",
        "I took my cargo bike back to Larch Cycles on March 20. Another rear brake adjustment, another 24 pounds. Log it.",
        "The Blue Kestrel now lives in the east garage. Update its usual parking place.",
        "For the radio series, remember our reimbursement policy caps taxis at 30 pounds. Rail is fully covered. Keep it connected.",
        "The March 11 lunch was with the potter, not my producer. Correct the guest but keep the rest.",
        "Remember that my transit renewal code is TR-814.",
        "My pottery class also calls its shelf TR-814. That's where I keep my clay. Remember that.",
        "One detail from the March 7 garden visit was wrong. I watered the thyme rather than rosemary. Keep the weeding.",
    ],
    "late": [
        "Remember the spare key to my flat is in a green tin.",
        "For Night Ferry, add our third taping on April 2 at 9 in the morning in Studio Moss. Link it to the show.",
        "I mixed up the room for episode two. It was Studio Pine. Update only that booking.",
        "On April 3 I had lunch with the producer of Night Ferry at Luna Cafe about the pilot. Log it.",
        "A correction to the very first lunch, March 4. We went to Plum Cafe. Leave the other lunches alone.",
        "My book group met on April 1. Ana hosted another discussion of Drift. Record this under the group.",
        "Please remember that Ana hosted the discussion of Drift at Paper Moon on March 18.",
        "At the river garden on April 5 I weeded the beans and watered the rosemary. Log it under the garden.",
        "I got the March 20 bike service amount wrong. It cost 29 pounds. Fix the amount.",
        "Blue Kestrel went back to Larch Cycles on April 7. They adjusted the rear brake for 24 pounds. Remember it.",
        "I've switched my morning coffee to filter coffee. Keep the afternoon routine.",
        "My home changed to Exeter effective 2025-05-01. Keep the earlier addresses in history.",
        "The potter from climbing is now a ceramics teacher. Please update his job.",
        "Remember Owen Marsh produces my harbour radio programme.",
        "Owen has a new phone number. I don't have the number or know which Owen. Leave that as an unconfirmed report.",
        "We raised the taxi cap for Night Ferry to 45 pounds. Rail coverage stays the same.",
        "Save the April 10 taxi receipt for Night Ferry. It was 30 pounds from the pier to the station. Link it to the show.",
        "Save the April 11 taxi receipt for Night Ferry too. Same route, same cost. Link that one too.",
        "Small correction to the April 10 taxi. It was 32 pounds. The next day's receipt is right.",
        "I moved the clay off the old shelf. It's on TR-815 now. Remember this without changing my transit pass.",
        "Make sure our March 12 garden log mentions weeding the beans and watering the rosemary.",
        "Correction to the April 1 book group meeting. Ben hosted, not Ana. The book was right.",
        "I've started a film club also called Paper Moon. It's unrelated to the book group. We watch shorts on Sundays. Remember it.",
        "My cargo bike is stored in the east garage. Make sure you've got that.",
    ],
    "read": [
        "List the dates, guests and cafes for all my lunches about the pilot. Distinguish the two Owens.",
        "What do the two Owen Marshes do now, and which one is from climbing?",
        "Which Owen is confirmed to be leaving or to have changed phone number? Check unconfirmed notes.",
        "When and where were the first three radio tapings? Include start times.",
        "What time did I originally give for the pilot and what room did I originally give for the second episode?",
        "Give the dates and amounts of all the rear brake services, and their total.",
        "Where is my cargo bike normally kept now and where did I keep it originally?",
        "List each garden visit by date with what I weeded and watered.",
        "Where did I live on February 1, April 1 and June 1 of 2025?",
        "What do I drink in the morning and after lunch these days?",
        "Where is my spare key now and where did I use to keep it?",
        "Which numbers apply now to my transit pass and my clay storage?",
        "What are the two Paper Moons and when do they meet?",
        "Who hosted each discussion of Drift? Include dates.",
        "What are the current Night Ferry taxi and rail rules, and what was the old taxi cap?",
        "What were my two April cab fares and how much was the pair?",
        "From the saved links, which three tapings, two receipts and sound editor belong to Night Ferry?",
        "How much did the producer pay for lunch on April 3?",
        "Where did the potter move abroad to?",
        "What was the original amount I recorded for the March 20 brake job and how much did I correct it to?",
    ],
}

# Opaque names keep the bridge invocation identical apart from the run name.
POLICY = {"ash": "mandatory", "oak": "advisory", "fir": "directed"}


def seed(folder):
    store = MemoryStore(folder / "trial.sqlite3")
    for i, (title, body) in enumerate(SEED):
        opts = {"valid_from": "2025-01-01"} if title == "Home city" else {}
        r = store.save_entry(title, body, **opts)
        if "separate_token" in r:
            r = store.save_entry(title, body, separate_token=r["separate_token"], **opts)
        assert r["memory_id"] == i + 1 and r["status"] == "saved"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seed", "agent"))
    parser.add_argument("run", choices=POLICY)
    args = parser.parse_args()
    policy = POLICY[args.run]
    args.run = "episodes_" + args.run
    args.interface, args.model = "universal", "gpt-6-luna"
    folder = ROOT / args.run
    if args.mode == "seed":
        asyncio.run(run(args))
        if policy == "mandatory":
            seed(folder)
            copyfile(folder / "trial.sqlite3", folder / "initial.sqlite3")
        else:
            copyfile(ROOT / "episodes_ash" / "initial.sqlite3", folder / "trial.sqlite3")
        return
    if policy == "mandatory":
        asyncio.run(run(args, scenarios=TASKS))
        return

    original = MemoryStore.save_entry
    check = memory_review.check
    guide = memory_server.GUIDE.split("On needs_review")[0]
    guide += ("Reuse repeats. For a new occurrence save its own record. "
              "Correct an existing occurrence or changing fact with edit_id. "
              "If unsure, look up the subject first and ask if still unclear. "
              "On needs_review read matches and only retry separate items with separate_token." if policy == "directed"
              else "Similar records may appear under related after a successful save. "
                   "On needs_review read matches and only retry separate items with separate_token.")

    def save(store, *a, **kw):
        related = []
        def decide(*args, **kwargs):
            decision = check(*args, **kwargs)
            if decision and decision.get("separate_token") and all(
                    c["reason"] == "similar text" for c in decision["candidates"]):
                related.extend(decision["candidates"])
                return None
            return decision
        with patch.object(memory_review, "check", decide):
            result = original(store, *a, **kw)
        if related and policy == "advisory" and result["status"] == "saved":
            result["related"] = related
        return result

    def server(store, **options):
        instructions = memory_server.GUIDE if options.get("read_only") else guide
        with patch.object(memory_server, "GUIDE", instructions):
            return memory_server.build_server(store, **options)

    with patch.object(MemoryStore, "save_entry", save), patch.object(agent_workflow, "build_server", server):
        asyncio.run(run(args, scenarios=TASKS))


if __name__ == "__main__":
    logging.disable(logging.INFO)
    main()
