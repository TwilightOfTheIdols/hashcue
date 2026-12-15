"""Compare two displays of the same read-only universal MCP responses."""
import argparse
import asyncio
import logging
from shutil import copyfile
from unittest.mock import patch

import memory_chat
from agent_workflow import ROOT, run
from episode_trial import TASKS


# Each row pairs numeric and compact readers, reversing the order on pass two.
GROUPS = {"ash": ("kite", "bay", "glen", "pier"),
          "oak": ("rock", "snow", "vale", "dale"),
          "fir": ("bird", "pond", "leaf", "rain")}
ORDERS = ((1, 3, 4, 6, 7, 8, 9, 10, 11, 14, 17, 19),
          (10, 11, 9, 14, 19, 7, 8, 1, 4, 3, 6, 17))


def compact(result):
    for item in result.get("matches", [result]):
        if "versions" in item:
            total = item.pop("versions")
            position = item.pop("version")
            if total > 1:
                suffix = " (latest)" if position == total else ""
                item["version"] = f"{position} of {total}{suffix}"
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seed", "agent"))
    parser.add_argument("label", choices=[s for group in GROUPS.values() for s in group])
    args = parser.parse_args()
    archive, i = next((a, group.index(args.label)) for a, group in GROUPS.items() if args.label in group)
    args.run = "label_" + args.label
    if args.mode == "seed":
        source = ROOT / ("episodes_" + archive)
        dest = ROOT / args.run
        dest.mkdir()
        copyfile(source / "late.sqlite3", dest / "trial.sqlite3")
        copyfile(source / "config.json", dest / "config.json")
        return

    questions = [TASKS["read"][q] for q in ORDERS[i // 2]]
    original = memory_chat.memory_call

    async def display(*params):
        result = await original(*params)
        return compact(result) if i in (1, 2) else result

    with patch.object(memory_chat, "memory_call", display):
        asyncio.run(run(args, scenarios={"read": questions}, phase_name="read"))


if __name__ == "__main__":
    logging.disable(logging.INFO)
    main()
