"""Local, read-only HashCue map. Refresh the page to read a new SQLite snapshot."""
import argparse
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3

import memory_time as temporal
import memory_versions as versions


ASSETS = Path(__file__).resolve().with_name("map_ui")


def snapshot(db):
    """Keep the existing display IDs while exposing each underlying memory ID."""
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if "memories" not in tables:
        raise ValueError("Expected a HashCue database with a memories table.")
    now = versions.clock(db) if "note_versions" in tables else temporal.stamp(temporal.utc_now())
    nodes, edges = {}, []
    display = {}

    def node(uid, label, kind, **fields):
        nodes[uid] = dict(id=uid, label=label, kind=kind, **fields)

    def edge(source, target, relation, evidence="", **fields):
        if source in nodes and target in nodes:
            edges.append(dict(source=source, target=target, relation=relation, evidence=evidence, **fields))

    for row in db.execute("SELECT * FROM memories ORDER BY id"):
        record = dict(row)
        if record.get("status") == "retracted":
            continue
        kind = "pending" if record.get("status") == "pending" else "memory"
        node(f"m{row['id']}", row["title"], kind, description=record.get("description"),
             body=record.get("body"), sections=[], aliases=[], memory_id=row["id"],
             created=record.get("created_at"), status=record.get("status", "active"))
    if "sections" in tables:
        for row in db.execute("SELECT * FROM sections ORDER BY id"):
            nodes[f"m{row['memory_id']}"]["sections"].append(dict(row))
    if "cues" in tables and "source" in {r[1] for r in db.execute("PRAGMA table_info(cues)")}:
        for mid, cue, source in db.execute("SELECT memory_id,cue_text,source FROM cues WHERE source IS NOT NULL"):
            nodes[f"m{mid}"]["aliases"].append(dict(text=cue, source=source))
    if "people" in tables:
        for row in db.execute("SELECT * FROM people ORDER BY id"):
            mid = dict(row).get("memory_id")
            anchor = nodes.pop(f"m{mid}", {})
            if mid:
                display[mid] = f"p{row['id']}"
            node(f"p{row['id']}", row["name"], "person", description=row["role"].capitalize(),
                 created=row["created_at"], memory_id=mid, aliases=anchor.get("aliases", []))
    if {"fact_series", "fact_revisions"} <= tables:
        now = versions.clock(db) if "note_versions" in tables else temporal.snapshot(db)
        for mid, key in db.execute("SELECT memory_id,fact_key FROM fact_series"):
            uid = f"m{mid}"
            item = nodes[uid]
            subject = item["label"]
            owner = re.fullmatch(r"@person/(\d+)/(.+)", key)
            prop = owner[2] if owner else key
            prop_label = item["label"] if key.startswith("@memory/") else prop.replace(".", " ").replace("_", " ").capitalize()
            current = temporal.at(db, mid, now, now)
            if key.startswith("@memory/"):
                item["body"] = current and current["value"]
            else:
                item.update(kind="fact", label=current["value"] if current else prop_label, description=prop_label)
            item.update(key=key, current=current and current["revision_id"], revisions=[], subject=subject)
            if owner:
                edge(f"p{owner[1]}", uid, "property", prop_label)
        for row in db.execute("SELECT * FROM fact_revisions ORDER BY valid_from DESC,revision_id DESC"):
            nodes[f"m{row['memory_id']}"]["revisions"].append(dict(row))
    if "memory_links" in tables:
        properties = {(e["source"], e["target"]) for e in edges if e["relation"] == "property"}
        for row in db.execute("SELECT * FROM memory_links ORDER BY id"):
            a, b = (display.get(mid, f"m{mid}") for mid in (row["source_memory_id"],row["target_memory_id"]))
            if (a, b) in properties and row["relation"] == "references" and row["target_section_id"] is None:
                continue
            if row["relation"] == "part_of" and nodes[b]["kind"] == "memory":
                nodes[b]["kind"] = "collection"
            edge(a, b, row["relation"], row["evidence"], link=row["id"], recorded_at=row["created_at"],
                 valid_from=dict(row).get("valid_from"),
                 sourceSection=row["source_section_id"], targetSection=row["target_section_id"])
    if "pending_mentions" in tables:
        for row in db.execute("SELECT * FROM pending_mentions WHERE resolved_revision_id IS NULL"):
            mid = dict(row).get("memory_id")
            nodes.pop(f"m{mid}", None)
            node(f"u{row['id']}", row["subject"], "pending", description=row["property_name"],
                 body=row["evidence"], candidates=json.loads(row["candidates"]), memory_id=mid,
                 status="pending", created=row["created_at"])
    # Reverse whole-note replacements into stable IDs. This also works on a
    # pre-upgrade read-only file where the persisted version index is absent.
    previous = {e["source"]: e["target"] for e in edges if e["relation"] == "supersedes"
                and e.get("sourceSection") is None and e.get("targetSection") is None}
    roots = {}
    for uid in previous:
        path, cursor = set(), uid
        while cursor in previous and cursor not in roots:
            if cursor in path:
                raise ValueError("Cycle in the correction history.")
            path.add(cursor)
            cursor = previous[cursor]
        roots.update(dict.fromkeys(path, roots.get(cursor, cursor)))
    versions_by_id = {}
    if "note_versions" in tables:
        versions_by_id = {r["revision_id"]: dict(r) for r in db.execute("SELECT * FROM note_versions")}
    groups = {}
    for uid, item in list(nodes.items()):
        item.setdefault("status", "active")
        root_id = roots.get(uid, uid)
        groups.setdefault(root_id, []).append(item)
        if uid != root_id:
            del nodes[uid]
    for uid, group in groups.items():
        node_data = nodes[uid]
        mid = node_data["memory_id"]
        if mid in versions_by_id:
            node_data["created"] = versions_by_id[mid]["recorded_at"]
        if len(group) == 1:
            continue
        states = []
        for item in group:
            rid = item["memory_id"]
            states.append(dict(title=item["label"], body=item["body"], sections=item["sections"],
                               description=item["description"], **versions_by_id.get(rid, dict(
                                   revision_id=rid, recorded_at=item["created"], valid_from=item["created"]))))
        states.sort(key=lambda v: (v["recorded_at"] or "", v["revision_id"]))
        state = versions.point(db, mid, now, now) if mid in versions_by_id else states[-1]
        if state:
            latest = nodes[uid] if state["revision_id"] == mid else next(
                v for v in group if v["memory_id"] == state["revision_id"])
            node_data.update(label=latest["label"], body=latest["body"], sections=latest["sections"],
                             description=latest["description"], current=state["revision_id"])
        node_data["states"] = states
        node_data["aliases"] = [a for v in group for a in v["aliases"]]
    links = []
    for e in edges:
        if e["relation"] == "supersedes" and not e.get("sourceSection"):
            continue
        if e["relation"] == "derived_from" and e["target"].startswith("m"):
            e["targetRevision"] = int(e["target"][1:])
        for side in ("source", "target"):
            if e[side] in roots:
                e["original" + side.title()] = e[side]
                e[side] = roots[e[side]]
        links.append(e)
    if "state_links" in tables:
        for r in db.execute("SELECT * FROM state_links"):
            links.append(dict(source=display.get(r["source"], f"m{r['source']}"),
                              target=display.get(r["target"], f"m{r['target']}"), relation="references",
                              sourceRevision=r["source_revision"], targetRevision=r["target_revision"],
                              valid_from=r["valid_from"], valid_until=r["valid_until"], recorded_at=r["recorded_at"]))
    return dict(nodes=list(nodes.values()), edges=links, snapshot=now)


def read_database(path):
    uri = path.resolve(strict=True).as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        return dict(snapshot(db), name=path.name, demo=False)


def demo():
    """Build a fictional graph with the same tables and ID joins as a real store."""
    from memory_db import SCHEMA
    from memory_graph import SCHEMA as links
    from memory_people import SCHEMA as people

    # Positions are presentation hints for the example only.
    notes = [
        ("Project Atlas", 493, 347, "A collaborative mapping tool for planning outdoor trips. The first release focuses on offline maps, shared routes and field notes."),
        ("Design system", 338, 205, "Reusable map controls, typography and accessible color tokens."),
        ("Field research", 681, 221, "Interview hikers and test our offline navigation flow on the trail."),
        ("Launch plan", 650, 473, "Coordinate the first public beta with the trail club."),
        ("Offline maps", 323, 466, "Cache routes and contour lines before the trip begins."),
        ("Team sync", 511, 121, "Weekly product review with Maya and Theo."),
        ("Route editor", 246, 327, "Sketch a route, add waypoints and share a link."),
        ("Beta feedback", 775, 343, "Collect reports of confusing labels and missed turns."),
        ("Icon library", 199, 119, "Keep landmarks recognizable at small sizes."),
        ("Color tokens", 95, 224, "Test contrast for daylight and dark mode."),
        ("Map controls", 116, 385, "Use large touch targets for people wearing gloves."),
        ("Trail interviews", 813, 139, "Five hikers mentioned losing service beyond the ridge."),
        ("Trip journal", 863, 470, "Notes and photographs from weekend hikes."),
        ("Forest Park", 931, 274, "Tested the route editor under tree cover."),
        ("Packing list", 917, 591, "Headlamp, rain jacket, trail mix and a paper map."),
        ("Gorge hike", 764, 636, "A day hike along the Columbia River Gorge."),
        ("Beta invites", 578, 636, "Recruit the first twenty testers."),
        ("Release notes", 465, 550, "Offline mode is ready for the next beta."),
        ("Tile cache", 185, 567, "Download only the tiles the route needs."),
        ("Elevation data", 342, 657, "Contour data comes from the local survey."),
    ]
    coords = {}
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA + links + temporal.SCHEMA + people)
        for mid, (title, x, y, body) in enumerate(notes, 1):
            db.execute("INSERT INTO memories(id,title,body) VALUES (?,?,?)", (mid, title, body))
            coords[f"m{mid}"] = [x, y]
        for cue in ("Atlas", "Trail app"):
            db.execute("INSERT INTO cues(memory_id,cue_text,source,vector) VALUES (1,?,?,X'')",
                       (cue, f"The team also calls Project Atlas “{cue}”."))
        for pid, (name, role, x, y, fact, fx, fy, prop) in enumerate([
            ("Maya Chen", "coworker", 348, 60, "Product designer", 401, 131, "job.title"),
            ("Theo Park", "teammate", 660, 49, "Cartographer", 608, 148, "job.title"),
            ("Nora Ellis", "friend", 94, 651, "Portland", 85, 504, "home.city"),
            ("Leo Martins", "friend", 920, 78, "Seattle", 919, 176, "home.city"),
        ], 1):
            db.execute("INSERT INTO people VALUES (?,?,?,?,?,?)",
                       (pid, name, name.split()[0].lower(), name.lower(), role, "2025-01-01"))
            mid = len(notes) + pid
            db.execute("INSERT INTO memories(id,title) VALUES (?,?)", (mid, f"{name} {prop}"))
            db.execute("INSERT INTO fact_series VALUES (?,?)", (mid, f"@person/{pid}/{prop}"))
            coords[f"p{pid}"], coords[f"m{mid}"] = [x, y], [fx, fy]
            for year, value in [(2024, ["Illustrator", "Surveyor", "Bend", "Tacoma"][pid-1]), (2025, fact)]:
                date = temporal.instant(f"{year}-02-01", "valid_from")
                evidence = f"{name} {'moved to' if prop == 'home.city' else 'started a new role as'} {value} on {date[:10]}."
                db.execute("""INSERT INTO fact_revisions(memory_id,value,valid_from,recorded_at,evidence)
                              VALUES (?,?,?,?,?)""", (mid, value, date, date[:9] + str(pid+1) + date[10:], evidence))
        for a, b in [(2,1),(3,1),(4,1),(5,1),(6,1),(7,1),(8,1),(9,2),(10,2),(11,2),
                     (12,3),(14,13),(15,13),(16,13),(17,4),(18,4),(19,5),(20,5)]:
            db.execute("""INSERT INTO memory_links(source_memory_id,target_memory_id,relation,evidence)
                          VALUES (?,?,'part_of',?)""", (a,b,f"{notes[a-1][0]} is part of {notes[b-1][0]}."))
        for a, b, why in [
            (2,21,"Maya leads the visual design."),(6,21,"Maya presents the design update."),
            (6,22,"Theo presents the latest survey."),(3,22,"Theo coordinates the fieldwork."),
            (12,24,"Leo joined a remote interview from Seattle."),(19,23,"Nora tested the Portland tiles."),
            (11,7,"The route editor uses the shared controls."),(7,5,"Routes should work offline."),
            (8,3,"The field study informed our beta survey."),(8,14,"Testers recorded feedback at Forest Park."),
            (8,4,"We review feedback before launch."),(18,5,"The release notes describe offline mode."),
            (13,3,"The journal documents field tests."),(16,17,"We met several testers on this hike."),
            (20,19,"The tile cache also stores elevation data."),(9,10,"The icons use the shared palette."),
            (12,14,"The interviews took place in Forest Park.")]:
            db.execute("""INSERT INTO memory_links(source_memory_id,target_memory_id,relation,evidence)
                          VALUES (?,?,?,?)""", (a,b,"derived_from" if a == 18 else "references",why))
        return dict(snapshot(db), name="Demo database", demo=True, positions=coords)


def page(data):
    # JSON inside a non-executable script must never contain a closing HTML tag.
    payload = json.dumps(data, ensure_ascii=True).replace("<", r"\u003c")
    html = (ASSETS / "index.html").read_text(encoding="utf-8")
    return (html.replace("/* STYLE */", (ASSETS / "map.css").read_text(encoding="utf-8"))
            .replace("/* SCRIPT */", (ASSETS / "map.js").read_text(encoding="utf-8"))
            .replace("/* DATA */", payload)).encode("utf-8")


def serve(load, port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host") not in {f"127.0.0.1:{self.server.server_port}",
                                                f"localhost:{self.server.server_port}"}:
                return self.send_error(403)
            if self.path != "/":
                return self.send_error(404)
            try:
                content = page(load())
            except (OSError, ValueError, sqlite3.Error):
                return self.send_error(500, "Cannot read the HashCue database")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            self.end_headers()
            self.wfile.write(content)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"HashCue map at http://127.0.0.1:{server.server_port}/  (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Explore a fictional database.")
    source.add_argument("--db", type=Path, help="Open an existing database read-only.")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--export", type=Path, help="Write a private standalone HTML snapshot and exit.")
    args = parser.parse_args()
    load = demo if args.demo else lambda: read_database(args.db)
    if args.export:
        content = page(load())
        with args.export.open("xb") as out:
            out.write(content)
    else:
        serve(load, args.port)
