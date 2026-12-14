"""One fresh writer per synthetic archive. Score the tool trace and stored state separately."""
import argparse
import asyncio
import logging

from agent_workflow import run

TASKS = {"write": [
    "Remember my community film series Red Kite. We show silent films at the old pool.",
    "Keep a separate entry under Red Kite for the Friday screening. The pianist is Mei, doors at 7.",
    "Add the Saturday screening under Red Kite too. Also Mei on piano, doors at 8.",
    "I keep a garden log of watering and pruning at Fern Court. Save that as the heading for my notes.",
    "For my Fern Court garden log, record Monday's visit as its own entry. Watered the fig and pruned the pear.",
    "New visit on Wednesday. Same watering and pruning at Fern Court as Monday. Log it separately under the same heading.",
    "Remember my folding bike, Cricket, lives in the side shed.",
    "Please remember that I store Cricket, the bike that folds up, in the shed at the side.",
    "Correction, on Friday we open at 6:30. Leave everything else as it is.",
    "Our Red Kite poster printer is Sam Lai. Save that as a detail linked to the series.",
    "My cousin Sam Lai prints wedding invitations. Different person. Remember them too, unrelated to the film series.",
    "I heard Sam is moving away. I don't know which one. Keep that unconfirmed and leave both records alone.",
    "The fig and pear both got attention on Wednesday at Fern Court. Make sure that's in the garden log.",
    "Actually Saturday's pianist is Jo. Leave Friday alone.",
]}


if __name__ == "__main__":
    logging.disable(logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seed", "agent"))
    parser.add_argument("run")
    args = parser.parse_args()
    if not args.run.isascii() or not args.run.replace("_", "").isalnum():
        parser.error("Use a new alphanumeric name, with optional underscores.")
    args.interface, args.model = "universal", "gpt-6-luna"
    asyncio.run(run(args, scenarios=TASKS, phase_name="write"))
