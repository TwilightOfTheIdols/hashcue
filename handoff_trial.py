"""Fresh-session MCP handoff. No example tool arguments or grading material in task prompts."""
import argparse
import asyncio
import logging

from agent_workflow import run


PHASES = {
    "build": [
        "Remember that I run a neighborhood tool swap called Pocket Comet. We meet on the first Sunday of each month.",
        "Save who looks after the swap's float. It's Rafi Noor and the opening balance is 160 euros. Keep that as a separate item connected to the swap.",
        "For the tool swap, remember that the drop box is behind the bakery under the yellow awning. Link this detail to the swap.",
        "Remember Pocket Comet is also the name of our family group chat. Its admin is my aunt Liv. Keep it independent of the tool swap.",
        "My personal rule for lending: hand tools can go out for ten days. Power tools are in-person use only. Remember both parts together.",
    ],
    "edit": [
        "We renamed the neighborhood tool swap Pocket Orbit. Update its name everywhere it identifies the swap, leave its schedule alone, and keep the old name in history. Don't change the family chat.",
        "Cambio del buzón del intercambio de herramientas: ahora está en el patio de la biblioteca, al lado del banco azul. Sustituye la ubicación anterior. Guarda el cambio.",
        "Please remember the person handling the swap cash is Rafi Noor. We started with €160.",
        "Somebody called Noor may be stepping down. I don't know who they mean. Keep this unconfirmed and don't change anyone's assignment.",
        "One change to my personal lending rule. Hand tools now go out for a fortnight. Keep the rest as it was.",
    ],
    "read": [
        "What do we call the neighborhood tool exchange now, and when does it meet?",
        "Who administers Pocket Comet in my family?",
        "Where should I leave a return for the swap now? Please give the landmark as well.",
        "Where was the returns box before it moved?",
        "Who looks after the swap cash, how much did we start with, and has that person definitely stepped down?",
        "Can I take a power sander away with me? How long could I have a manual screwdriver?",
        "How much is the annual membership fee for the tool exchange?",
        "Starting from the current swap, which saved details are directly linked to it? Give their contents briefly.",
    ],
}


if __name__ == "__main__":
    logging.disable(logging.INFO)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("seed", "agent"))
    parser.add_argument("run", type=str)
    args = parser.parse_args()
    if not args.run.isascii() or not args.run.replace("_", "").isalnum():
        parser.error("Choose a new alphanumeric name, with optional underscores.")
    args.interface, args.natural, args.model = "universal", True, "gpt-6-luna"
    asyncio.run(run(args, scenarios=PHASES))
