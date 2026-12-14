"""One synthetic year of local journals and fresh agent sessions on a shared DB."""
import argparse
import asyncio
from contextlib import closing
import datetime as dt
import json
import logging
import re
import sqlite3
from unittest.mock import patch

from mcp.shared.memory import create_connected_server_and_client_session

from agent_workflow import ROOT, run
from memory_chat import memory_call
from memory_db import MemoryStore, QUERY_INSTRUCTION
from memory_server import build_server
from ollama_local import embed

SESSIONS = {
    "start": (1, [
        "Remember Northline, the oral history podcast I'm making about night trains.",
        "Our producer for Northline is Mira Bell. Save her separately and connect her to the podcast.",
        "Keep track of the conductor interview for Northline, in Birch Room at 09:30. Associate it with the project.",
        "Remember my kayak named Lark. It's in locker LK-381 at Hill Pier.",
        "Remember my home base is Durham effective 2025-01-01. Keep a dated history of where I live.",
    ]),
    "spring": (76, [
        "Please remember Northlight, my print exhibition about winter gardens.",
        "Mira Cole is my printer on Northlight. Remember her separately and connect her to that exhibition.",
        "I got the room for the conductor interview wrong. Correct it to Alder Room. Same time.",
        "Remember the proof review for Northlight in Birch Room at 14:00. Keep it with the exhibition.",
        "Please record my move to York effective 2025-03-17 on my home timeline.",
    ]),
    "summer": (154, [
        "Someone says Mira is leaving one of the projects. Save that as pending until I know which Mira. Don't change confirmed details.",
        "Remind me which Mira produces the oral history podcast and which is the printer.",
        "I need you to remember my kayak Lark is in locker LK-381 at Hill Pier.",
        "Please update the proof review to 15:00, keep the room and preserve the old version.",
        "Remember to associate the new mixing session with Northline. It is in Cedar Room at noon.",
    ]),
    "autumn": (239, [
        "Please update my kayak locker to LK-742. Same pier.",
        "I'm moving to Leeds effective 2025-08-27. Please add that to my home history.",
        "Our conductor interview is now at 10:15. Update the time, keep the corrected room and the earlier versions.",
        "Who is confirmed to be leaving either of my projects? Please check both people and anything pending.",
        "Please remember our sound engineer Theo Park as a separate entry connected to Northline.",
    ]),
    "winter": (331, [
        "What room and time did we first have for the conductor interview, before any corrections?",
        "Please correct the proof review room to Fern Room and leave its latest time intact.",
        "Remind me of my home on 2025-06-01 and where I live now.",
        "Remember the exhibition catalogue for Northlight as its own entry. The print run is 270 copies. Tie it to the show.",
        "I repeated myself about Mira leaving. It's still only a rumour, no changes. Which of the two does the printing?",
    ]),
    "read": (365, [
        "Who produces my night train podcast?",
        "Who is the printer on the winter garden show?",
        "Where and when is the conductor interview now?",
        "Where and when was that conductor interview originally scheduled?",
        "What's the latest time and room for the exhibition proof review?",
        "Where is my kayak and which locker should I open?",
        "Which city was home on 2025-02-01, on 2025-06-01, and at the end of 2025?",
        "Which of my two Miras has a confirmed departure? Check both and the pending list.",
        "How many catalogues are we printing for the exhibition?",
        "From the project links, list the people and sessions connected to Northline.",
        "Do you know the amount of the podcast studio rental deposit? Don't speculate.",
        "What was the dispatch reference for the journal entry on 2025-05-13?",
    ]),
}


TOPICS = [
    ("Field recordings", "Logged platform ambience", "Lake Street", "station chimes"),
    ("Garden notes", "Inspected the winter beds", "Stonebridge", "new seedlings"),
    ("Pier club", "Signed off the boat inspection", "East Pier", "storage tags"),
    ("Print archive", "Filed proof sheets", "Mill House", "paper samples"),
    ("Rail archive", "Transcribed the station interview", "Old Depot", "train timetables"),
    ("Studio diary", "Tested the microphones", "Birch Studio", "mixing notes"),
    ("Walking routes", "Checked the towpath", "North Quay", "route markers"),
    ("Volunteer rota", "Confirmed the evening shift", "Alder Hall", "shift changes"),
]


def journal(day):
    date = dt.date(2025, 1, 1) + dt.timedelta(days=day-1)
    topic, action, place, detail = TOPICS[(day * 3) % len(TOPICS)]
    code = f"JR-{(day * 439 + 1337) % 10000:04d}"
    return topic, f"{place} · {date}", f"{action} at {place}. Filed {detail}. Dispatch reference {code}."


def events(folder):
    return [json.loads(line) for line in (folder/"events.jsonl").read_text(encoding="utf-8").splitlines()]


def import_journal_item(store, title, content, part_of=None):
    """The fixture defines eight separate headings and one distinct event per day."""
    # The importer knows a daily note is distinct from its heading.
    links = dict(part_of=part_of, distinct_from=part_of)
    result = store.save_entry(title, content, **links)
    if result["status"] == "needs_review" and "separate_token" in result:
        result = store.save_entry(title, content, **links, separate_token=result["separate_token"])
    if result["status"] not in ("saved", "already_saved"):
        raise ValueError(result)
    return result["memory_id"]


def advance(folder, phase):
    day, tasks = SESSIONS[phase]
    done = {e["case"] for e in events(folder) if e["phase"] == phase and e["answer"]}
    if done != set(range(len(tasks))):
        raise ValueError(f"Missing answers for {set(range(len(tasks))) - done}")
    phases = list(SESSIONS)
    following = phases[phases.index(phase)+1] if phase != "read" else "done"
    store = MemoryStore(folder/"trial.sqlite3")
    with closing(store.connect()) as db, closing(sqlite3.connect(folder/f"{phase}.sqlite3")) as snap:
        db.backup(snap)
    if following != "done":
        # A daily import, separate from the model's writes. Batch only embeddings.
        parents = {topic: import_journal_item(store, topic, f"2025 log of {detail}.")
                   for topic, _, _, detail in TOPICS}
        rows = [journal(i) for i in range(day if day==1 else day+1, SESSIONS[following][0]+1)]
        for i in range(0, len(rows), 16):
            batch = rows[i:i+16]
            texts = [f"{title}\n{body}" for _, title, body in batch]
            vectors = dict(zip(texts, embed(texts), strict=True))
            with patch("memory_db.embed", lambda keys: [vectors[k] for k in keys]):
                for topic, title, body in batch:
                    import_journal_item(store, title, body, part_of=parents[topic])
    (folder/"phase.txt").write_text(following)
    with closing(store.connect()) as db:
        print(following, db.execute("SELECT count(*) FROM memories").fetchone()[0], "rows")


PROBES = [
    (0, "Who produces my podcast about night trains?"),
    (1, "Who is the printer on the winter garden show?"),
    (2, "Where and when is the conductor interview?"),
    (3, "Where is my kayak Lark stored?"),
    (4, "Where do I live? Home base"),
    (5, "When is the exhibition proof review?"),
]


async def probe(folder, log):
    """Track reachability of the first identity across snapshots, even if a duplicate exists."""
    receipts = {}
    for event in log:
        for name, _, result in event["calls"]:
            if name == "remember" and result.get("status") == "saved":
                receipts.setdefault((event["phase"],event["case"]), result["memory_id"])
    targets = [receipts.get(k) for k in (("start",1),("spring",1),("start",2),("start",3),("start",4),("spring",3))]
    table = []
    for phase, (day, _) in SESSIONS.items():
        # Run schema setup against a scratch copy to keep the checkpoint immutable.
        path = folder/f"{phase}.sqlite3"
        if not path.exists():
            raise ValueError("Finish the simulation before measuring.")
        with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True)) as original:
            with closing(sqlite3.connect(folder/"probe.sqlite3")) as dest:
                original.backup(dest)
        store = MemoryStore(folder/"probe.sqlite3")
        ranks = {}
        with closing(store.connect()) as db:
            count = db.execute("SELECT count(*) FROM memories").fetchone()[0]
        server = build_server(store, universal=True, read_only=True)
        async with create_connected_server_and_client_session(server) as client:
            for idx, q in PROBES:
                mid = targets[idx]
                if not mid or phase == "start" and idx in (1,5):
                    continue
                current = store.read_entry(mid)["memory_id"]
                hits = (await memory_call(client, "recall", {"query": q}))["matches"]
                ids = [r["memory_id"] for r in hits]
                ranks[q] = ids.index(current)+1 if current in ids else None
        table.append(dict(day=day, rows=count, ranks=ranks))
    return table


async def date_checks(folder):
    """Paired retrieval check. Use the same embeddings and snapshot for both menus."""
    path = (folder/"read.sqlite3").resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as snap:
        with closing(sqlite3.connect(folder/"dates.sqlite3")) as dest:
            snap.backup(dest)
    store = MemoryStore(folder/"dates.sqlite3")
    with closing(store.connect()) as db:
        targets = dict(db.execute("SELECT title,id FROM memories"))
    queries = {}
    for day in range(1, 366):
        _, title, _ = journal(day)
        date = title.split(" · ")[1]
        queries[f"What was the dispatch reference for the journal entry on {date}?"] = targets[title]
    texts = [f"Instruct: {QUERY_INSTRUCTION}\nQuery: {q}" for q in queries]
    vectors = {}
    for start in range(0,len(texts),16):
        batch = texts[start:start+16]
        vectors.update(zip(batch, embed(batch), strict=True))
    results = {}
    with patch("memory_db.embed", lambda keys: [vectors[k] for k in keys]):
        for menu in ("classic", "universal"):
            server = build_server(store, universal=menu=="universal", read_only=True)
            async with create_connected_server_and_client_session(server) as client:
                ranks = {}
                for query, target in queries.items():
                    hits = (await memory_call(client, "recall", {"query":query}))["matches"]
                    ids = [hit["memory_id"] for hit in hits]
                    ranks[query] = ids.index(target)+1 if target in ids else None
                results[menu] = ranks
                print(menu, "top1", list(ranks.values()).count(1), "top5", sum(bool(r) for r in ranks.values()), flush=True)
    (folder/"dates.json").write_text(json.dumps(results, indent=2), encoding="utf-8")


def report(folder):
    log = events(folder)
    ranks = asyncio.run(probe(folder, log))
    calls = [c for e in log for c in e["calls"]]
    session = {}
    for phase, (day, tasks) in SESSIONS.items():
        cases = []
        for i, task in enumerate(tasks):
            rows = [e for e in log if e["case"]==i and e["phase"]==phase]
            actions = [c for row in rows for c in row["calls"]]
            cases.append(dict(request=task, answer=" ".join(r["answer"] for r in rows if r["answer"]),
                              calls=len(actions), opened=[a for n,a,r in actions if n=="read" and "error" not in r],
                              writes=[r for n,a,r in actions if n=="remember"]))
        session[phase] = dict(day=day, cases=cases)
    result = dict(ranks=ranks, calls=len(calls), errors=sum("error" in c[2] for c in calls),
                  writes=sum(c[0]=="remember" for c in calls), sessions=session)
    (folder/"report.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    for row in ranks:
        print(row["day"],row["rows"],list(row["ranks"].values()))
    print("Tools",len(calls),"Errors",result["errors"],"Save attempts",result["writes"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("init", "agent", "advance", "report", "dates"))
    parser.add_argument("run")
    args = parser.parse_args()
    if not re.fullmatch("[a-z0-9_-]+", args.run):
        parser.error("Choose a lowercase name.")
    folder = ROOT / args.run
    state = folder / "phase.txt"
    if args.mode == "init":
        args.mode, args.interface, args.model = "seed", "universal", "gpt-6-luna"
        asyncio.run(run(args))
        state.write_text("start")
        return
    phase = state.read_text().strip()
    if args.mode == "agent":
        asyncio.run(run(args, scenarios={phase: SESSIONS[phase][1]}, phase_name=phase))
    elif args.mode == "advance":
        advance(folder, phase)
    elif args.mode == "dates":
        asyncio.run(date_checks(folder))
    else:
        report(folder)


if __name__ == "__main__":
    logging.disable(logging.INFO)
    main()
